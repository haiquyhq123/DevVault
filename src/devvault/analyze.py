import ast
import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

from .models import Edge, Graph, Symbol

SKIP_DIRS = {
    ".devvault",
    ".git",
    ".kilo",
    ".kilocode",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "node_modules",
    "venv",
}

# Author: Le Hai Quy Bui
# Paremeter:
# root: Path - the root directory to scan
# Output:
# Iterator[Path] - an iterator over all Python files in the root directory
# Description: iter_python_files is a helper function that iterates over all Python files in the root directory.
# use return Iterator and use yeild to save memory because it does not load all files into memory at once
def iter_python_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS)
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                yield Path(dirpath) / filename

# Author: Le Hai Quy Bui
# Paremeter:
# data: bytes - the data to process
# Output:
# list[int] - a list of line start offsets
# Description: _line_start_offsets is a helper function that calculates the line start offsets for a given data.
def _line_start_offsets(data: bytes) -> list[int]:
    offsets = [0]
    for line in data.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets

# Author: Le Hai Quy Bui
# Paremeter:
# node: ast.expr - the node to process
# Output:
# str | None - the call target
# Description: _call_target is a helper function that resolves the call target for a given node
# do this because we only care about the name of the call target
def _call_target(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_target(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return None

# this is a class that uses the visitor pattern to traverse the AST
# and collect information about the code
class _FileAnalyzer(ast.NodeVisitor):
    def __init__(self, rel_path: str, data: bytes) -> None:
        self.rel_path = rel_path
        self.data = data
        self.line_offsets = _line_start_offsets(data)
        self.scope: list[tuple[str, str]] = []
        self.call_stack: list[list[str]] = []
        self.items: list[tuple[Symbol, list[str]]] = []

    def _start_byte(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> int:
        decorators = getattr(node, "decorator_list", [])
        if decorators:
            first = min(
                decorators,
                key=lambda decorator: (decorator.lineno, decorator.col_offset),
            )
            return self.line_offsets[first.lineno - 1] + max(first.col_offset - 1, 0)
        return self.line_offsets[node.lineno - 1] + node.col_offset

    def _end_byte(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> int:
        if node.end_lineno is None or node.end_col_offset is None:
            raise ValueError(f"AST node {node.name!r} has no end position")
        return self.line_offsets[node.end_lineno - 1] + node.end_col_offset

    def _add_symbol(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
        kind: str,
        raw_calls: list[str],
    ) -> None:
        qualname = ".".join([name for name, _ in self.scope] + [node.name])
        start = self._start_byte(node)
        end = self._end_byte(node)
        content = self.data[start:end]
        symbol = Symbol(
            id=f"{self.rel_path}::{qualname}",
            name=node.name,
            qualname=qualname,
            kind=kind,
            file=self.rel_path,
            start_byte=start,
            end_byte=end,
            content_hash=f"sha256:{hashlib.sha256(content).hexdigest()}",
        )
        self.items.append((symbol, raw_calls))

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add_symbol(node, "class", [])
        self.scope.append((node.name, "class"))
        self.generic_visit(node)
        self.scope.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        kind = "method" if self.scope and self.scope[-1][1] == "class" else "function"
        raw_calls: list[str] = []
        self._add_symbol(node, kind, raw_calls)
        self.scope.append((node.name, "function"))
        self.call_stack.append(raw_calls)
        self.generic_visit(node)
        self.call_stack.pop()
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Call(self, node: ast.Call) -> None:
        if self.call_stack:
            target = _call_target(node.func)
            if target is not None:
                self.call_stack[-1].append(target)
        self.generic_visit(node)

# Author: Le Hai Quy Bui
# Paremeter:
# root: Path - the root directory to scan
# path: Path - the path to the Python file to process
# Output:
# list[tuple[Symbol, list[str]]] - a list of tuples of symbols and their raw calls
# Description: parse_file is a helper function that parses a Python file and collects information about the code
# do this because it is used by analyze_directory to collect information about the code
def parse_file(root: Path, path: Path) -> list[tuple[Symbol, list[str]]]:
    rel_path = path.relative_to(root).as_posix()
    data = path.read_bytes()
    try:
        tree = ast.parse(data, filename=rel_path)
    except SyntaxError:
        return []
    analyzer = _FileAnalyzer(rel_path, data)
    analyzer.visit(tree)
    return analyzer.items

# Author: Le Hai Quy Bui
# Paremeter:
# call: str - the raw call to resolve
# source: Symbol - the source symbol
# by_name: dict[str, list[Symbol]] - a dictionary of symbols by name
# Output:
# Symbol | None - the resolved symbol
# Description: _resolve_call is a helper function that resolves a call to a symbol
def _resolve_call(
    call: str, source: Symbol, by_name: dict[str, list[Symbol]]
) -> Symbol | None:
    leaf = call.rsplit(".", 1)[-1]
    candidates = by_name.get(leaf, [])
    if not candidates:
        return None

    if "." in call:
        exact = [
            candidate
            for candidate in candidates
            if candidate.qualname == call or candidate.qualname.endswith(f".{call}")
        ]
        if len(exact) == 1:
            return exact[0]

    same_file = [candidate for candidate in candidates if candidate.file == source.file]
    if len(same_file) == 1:
        return same_file[0]
    if len(candidates) == 1:
        return candidates[0]
    return None

# Author: Le Hai Quy Bui
# Paremeter:
# root: Path - the root directory to scan
# Output:
# Graph - the call graph
# Description: analyze_directory is a function that analyzes a directory and creates a call graph
# do this because it is used by analyze_directory to collect information about the code
def analyze_directory(root: Path) -> Graph:
    root = root.resolve()
    parsed: list[tuple[Symbol, list[str]]] = []
    for path in iter_python_files(root):
        parsed.extend(parse_file(root, path))

    symbols = [symbol for symbol, _ in parsed]
    by_name: dict[str, list[Symbol]] = {}
    for symbol in symbols:
        by_name.setdefault(symbol.name, []).append(symbol)

    edges: list[Edge] = []
    for symbol, raw_calls in parsed:
        seen: set[str] = set()
        for raw_call in raw_calls:
            if raw_call in seen:
                continue
            seen.add(raw_call)
            target = _resolve_call(raw_call, symbol, by_name)
            edges.append(
                Edge(
                    source=symbol.id,
                    target=target.id if target is not None else raw_call,
                    kind="calls",
                    resolved=target is not None,
                )
            )

    return Graph(symbols=symbols, edges=edges)
