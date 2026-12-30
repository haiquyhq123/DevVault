import hashlib
import os
from datetime import date
from pathlib import Path

import nbformat
from nbclient import NotebookClient

from .models import Anchor, Graph, Symbol
from .slice import read_source, symbol_line


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the call graph that holds the call edges
# symbols: list[Symbol] - the symbols that will become notebook cells
# Output:
# list[Symbol] - the same symbols ordered so dependencies come first
# Description: dependency_order sorts the slice so every function appears after
# the functions it calls. This lets notebook cells run from top to bottom.
# Only resolved "calls" edges between the given symbols are used, so edges that
# point outside the slice or come from other edge kinds do not change the order.
# Cycles are allowed: a symbol that is already being visited is skipped, so the
# walk always finishes. Sorting ids and dependencies keeps the order stable.
def dependency_order(graph: Graph, symbols: list[Symbol]) -> list[Symbol]:
    by_id = {symbol.id: symbol for symbol in symbols}
    deps: dict[str, set[str]] = {symbol.id: set() for symbol in symbols}

    for edge in graph.edges:
        if (
            edge.kind == "calls"
            and edge.resolved
            and edge.source in by_id
            and edge.target in by_id
        ):
            deps[edge.source].add(edge.target)

    ordered: list[Symbol] = []
    # state: missing = not visited yet, 1 = still visiting, 2 = finished
    state: dict[str, int] = {}

    def visit(symbol_id: str) -> None:
        if state.get(symbol_id) in (1, 2):
            return
        state[symbol_id] = 1
        for dep in sorted(deps[symbol_id]):
            visit(dep)
        state[symbol_id] = 2
        ordered.append(by_id[symbol_id])

    for symbol_id in sorted(by_id):
        visit(symbol_id)

    return ordered


def import_path_for(root: Path, target: Symbol) -> str:
    source_dir = (root / target.file).parent.resolve()
    return Path(os.path.relpath(source_dir, Path.cwd())).as_posix()


def _hash_source(source: str) -> str:
    return "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()


def _header_source(root: Path, target: Symbol, anchor: Anchor) -> str:
    line = symbol_line(root, target)
    commit = anchor.base_commit_sha or "(not a git repository)"
    return (
        f"# DevVault notebook: `{target.qualname}`\n\n"
        f"- Symbol: `{target.id}`\n"
        f"- Source: `{anchor.file}:{line}`\n"
        f"- Base commit: `{commit}`\n"
        f"- Created: {date.today().isoformat()}\n\n"
        "Instructions: edit a function cell, then run the **Apply edits** cell "
        "at the end.\n"
    )


def _setup_source(import_path: str) -> str:
    return (
        "import sys\n"
        "from pathlib import Path\n\n"
        f"source_root = Path({import_path!r}).resolve()\n"
        "if not source_root.is_dir():\n"
        '    raise FileNotFoundError(f"Source root not found: {source_root}")\n'
        "if str(source_root) not in sys.path:\n"
        "    sys.path.insert(0, str(source_root))\n"
    )


def _try_it_source(target: Symbol) -> str:
    module = Path(target.file).stem
    if module == "orders" and target.name == "process_order":
        return (
            "import orders\n"
            "from users import User\n\n"
            "items = [\n"
            "    {'price': 10.0, 'qty': 2},\n"
            "    {'price': 5.0, 'qty': 1},\n"
            "]\n"
            "print('member:', orders.process_order(items, User('Ada', True)))\n"
            "print('non-member:', orders.process_order(items, User('Bob', False)))\n"
        )
    return (
        "import importlib\n\n"
        f"module = importlib.import_module({module!r})\n"
        f"print(module.{target.qualname})\n"
    )


def build_notebook(
    root: Path,
    target: Symbol,
    symbols: list[Symbol],
    anchors: list[Anchor],
    import_path: str,
    notebook_path: Path,
) -> nbformat.NotebookNode:
    anchors_by_id = {anchor.symbol_id: anchor for anchor in anchors}
    target_anchor = anchors_by_id[target.id]
    cells = [
        nbformat.v4.new_markdown_cell(_header_source(root, target, target_anchor)),
        nbformat.v4.new_code_cell(_setup_source(import_path)),
    ]

    for symbol in symbols:
        anchor = anchors_by_id[symbol.id]
        line = symbol_line(root, symbol)
        cells.append(
            nbformat.v4.new_markdown_cell(
                f"## `{symbol.qualname}` — `{anchor.file}:{line}`"
            )
        )
        source = read_source(root, symbol)
        metadata = {
            **anchor.to_dict(),
            "original_source_hash": _hash_source(source),
        }
        cells.append(nbformat.v4.new_code_cell(source, metadata={"devvault": metadata}))

    cells.append(
        nbformat.v4.new_markdown_cell(
            "## What this does\n\n"
            "_A plain-English explanation will be added here in a later phase._"
        )
    )
    cells.append(nbformat.v4.new_code_cell(_try_it_source(target)))
    cells.append(
        nbformat.v4.new_markdown_cell(
            "## Merge your edits\n\n"
            "Save the notebook, then run:\n\n"
            "```bash\n"
            f"devvault merge {notebook_path.as_posix()}\n"
            "```\n\n"
            "The merge creates a new `devvault/...` branch and leaves `main` "
            "untouched.\n"
        )
    )

    notebook = nbformat.v4.new_notebook(cells=cells)
    notebook.metadata["kernelspec"] = {
        "display_name": "Python 3",
        "language": "python",
        "name": "python3",
    }
    notebook.metadata["language_info"] = {"name": "python"}
    return notebook


def write_notebook(notebook: nbformat.NotebookNode, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(notebook, str(path))


def execute_notebook(path: Path, cwd: Path) -> None:
    notebook = nbformat.read(str(path), as_version=4)
    client = NotebookClient(
        notebook,
        timeout=120,
        kernel_name="python3",
        resources={"metadata": {"path": str(cwd)}},
    )
    client.execute()
    nbformat.write(notebook, str(path))
