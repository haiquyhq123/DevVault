import hashlib
import subprocess
from pathlib import Path

from .graph import bfs_distances
from .models import Anchor, Graph, Symbol


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the whole call graph
# name: str - the name or id the user typed
# Output:
# list[Symbol] - every symbol that matches the name
# Description: find_symbol_candidates looks for a symbol in two passes.
# First it tries an exact match on the full id or qualname.
# If nothing matches, it tries a short-name match, for example
# "total" can match "Order.total".
# It returns all matches so the caller can report when the name is ambiguous.
def find_symbol_candidates(graph: Graph, name: str) -> list[Symbol]:
    if not name:
        return []
    exact = [s for s in graph.symbols if s.id == name or s.qualname == name]
    if exact:
        return exact
    return [
        s
        for s in graph.symbols
        if s.qualname.endswith(f".{name}") or s.id.endswith(f"::{name}")
    ]


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the call graph
# name: str - the name of the symbol to find
# Output:
# Symbol | None - the found symbol or None if not found
# Description: find_symbol uses find_symbol_candidates and returns the symbol
# only when there is exactly one match. Zero or many matches give None.
def find_symbol(graph: Graph, name: str) -> Symbol | None:
    candidates = find_symbol_candidates(graph, name)
    return candidates[0] if len(candidates) == 1 else None


# Author: Le Hai Quy Bui
# Parameter:
# symbol: Symbol - one symbol from the graph
# Output:
# bool - True if the symbol belongs to a test file
# Description: checks the usual test file patterns: names starting with "test_",
# names ending with "_test.py", or files inside a "tests" folder.
# This is used to hide tests from a slice unless the user passes --tests.
def is_test_symbol(symbol: Symbol) -> bool:
    path = Path(symbol.file)
    return (
        path.name.startswith("test_")
        or path.name.endswith("_test.py")
        or "tests" in path.parts
    )


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the call graph to filter
# include_tests: bool - keep test symbols when True
# keep_id: str | None - always keep this symbol, usually the slice target
# Output:
# Graph - a new graph with test symbols removed when needed
# Description: when include_tests is False, build a set of allowed symbol ids,
# then keep only the symbols and edges inside that set.
# Unresolved call edges are kept because their target is a plain name, not a symbol.
def filter_tests(
    graph: Graph, include_tests: bool, keep_id: str | None = None
) -> Graph:
    if include_tests:
        return graph
    allowed = {
        symbol.id
        for symbol in graph.symbols
        if not is_test_symbol(symbol) or symbol.id == keep_id
    }
    return Graph(
        symbols=[symbol for symbol in graph.symbols if symbol.id in allowed],
        edges=[
            edge
            for edge in graph.edges
            if edge.source in allowed and (edge.target in allowed or not edge.resolved)
        ],
    )


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the call graph
# target_id: str - the id of the target symbol
# depth: int - the depth of the slice
# Output:
# list[tuple[Symbol, int]] - pairs of (symbol, distance from target)
# Description: collect_slice calls bfs_distances to find reachable symbols
# from the target in both directions (callers and callees).
# The target has distance 0, direct neighbors have 1, and so on.
# It joins the ids back to Symbol objects and sorts by (distance, symbol.id).
def collect_slice(graph, target_id, depth=2) -> list[tuple[Symbol, int]]:
    distances = bfs_distances(graph.edges, target_id, max_depth=depth, direction="both")
    by_id = {symbol.id: symbol for symbol in graph.symbols}
    result = []
    for id, d in distances.items():
        if id in by_id:
            result.append((by_id[id], d))
    result.sort(key=lambda x: (x[1], x[0].id))
    return result


# Author: Le Hai Quy Bui
# Parameter:
# symbol: Symbol - the symbol to estimate
# Output:
# int - rough number of tokens in the symbol source
# Description: a common rule of thumb is 1 token for every 4 bytes of code.
# We round up so tiny symbols still count as at least 1 token.
# This is only a rough budget estimate, not a real tokenizer, and it counts
# symbol source bytes only (not Markdown headings or anchor metadata).
def estimate_tokens(symbol: Symbol) -> int:
    byte_length = symbol.end_byte - symbol.start_byte
    return max(1, (byte_length + 3) // 4)


# Author: Le Hai Quy Bui
# Parameter:
# symbols: list[tuple[Symbol, int]] - symbols ordered by importance
# budget: int - maximum approximate token count
# Output:
# tuple[list[tuple[Symbol, int]], list[tuple[Symbol, int]]] - kept and skipped symbols
# Description: walk the symbols in order and add them while they fit in the budget.
# When the next symbol would go over the budget, stop there and put it and
# everything after it into skipped. This keeps the slice under the budget
# and lets the caller tell the user what was cut. Per the budget contract,
# only symbol source tokens count; Markdown headings and anchors do not.
def apply_budget(
    symbols: list[tuple[Symbol, int]], budget: int
) -> tuple[list[tuple[Symbol, int]], list[tuple[Symbol, int]]]:
    if budget < 0:
        raise ValueError("budget must be >= 0")
    kept: list[tuple[Symbol, int]] = []
    skipped: list[tuple[Symbol, int]] = []
    used = 0
    for index, (symbol, distance) in enumerate(symbols):
        cost = estimate_tokens(symbol)
        if used + cost > budget:
            skipped.extend(symbols[index:])
            break
        kept.append((symbol, distance))
        used += cost
    return kept, skipped


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory being analyzed
# symbol: Symbol - the symbol whose source we want
# Output:
# str - the exact source code of the symbol
# Description: read the file as bytes and slice it with the symbol byte range.
# Reading bytes (not text) keeps the AST byte offsets exact.
# Finally decode the bytes to a normal Python string.
def read_source(root: Path, symbol: Symbol) -> str:
    data = (root / symbol.file).read_bytes()
    return data[symbol.start_byte : symbol.end_byte].decode("utf-8")


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory being analyzed
# symbol: Symbol - the symbol whose line number we want
# Output:
# int - the 1-based line number where the symbol starts
# Description: count how many newlines appear before start_byte,
# then add 1 because line numbers start at 1.
def symbol_line(root: Path, symbol: Symbol) -> int:
    data = (root / symbol.file).read_bytes()
    return data[: symbol.start_byte].count(b"\n") + 1


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the folder where git should run
# *args: str - the git arguments, for example "rev-parse" and "HEAD"
# Output:
# str | None - the trimmed command output, or None if git failed
# Description: a small wrapper around subprocess to run read-only git commands.
# Returning None on failure lets anchors still work outside a git repository.
def _git(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory being analyzed
# symbols: list[Symbol] - the symbols that made it into the slice
# Output:
# list[Anchor] - one anchor per kept symbol
# Description: an anchor remembers exactly where a piece of code came from:
# file, qualified name, byte range, content hash, and the git commit at slice time.
# The file path is made relative to the repository root so it still works
# when the repo is moved. If there is no git repo, use the relative symbol path
# and an empty commit sha instead of crashing.
def make_anchors(root: Path, symbols: list[Symbol]) -> list[Anchor]:
    root = root.resolve()
    base_commit_sha = _git(root, "rev-parse", "HEAD") or ""
    repo_root = _git(root, "rev-parse", "--show-toplevel")

    anchors = []
    for symbol in symbols:
        file = symbol.file
        if repo_root:
            try:
                file = (
                    (root / symbol.file)
                    .resolve()
                    .relative_to(Path(repo_root).resolve())
                    .as_posix()
                )
            except ValueError:
                pass
        anchors.append(
            Anchor(
                symbol_id=symbol.id,
                file=file,
                qualname=symbol.qualname,
                start_byte=symbol.start_byte,
                end_byte=symbol.end_byte,
                base_commit_sha=base_commit_sha,
                content_hash=symbol.content_hash,
            )
        )
    return anchors


# Author: Le Hai Quy Bui
# Parameter:
# repo_root: Path - the repository root that anchor.file is relative to
# anchor: Anchor - the recorded location and content hash to verify
# Output:
# bool - True when the bytes at the recorded range still match the hash
# Description: verify_anchor is the staleness check Phase 7 depends on. It
# reads the current file bytes, slices the recorded byte range, and compares
# the SHA-256 hash with anchor.content_hash. A missing file or an out-of-range
# anchor returns False instead of raising, so callers get a simple yes/no.
def verify_anchor(repo_root: Path, anchor: Anchor) -> bool:
    try:
        data = (repo_root / anchor.file).read_bytes()
    except OSError:
        return False
    if not (0 <= anchor.start_byte <= anchor.end_byte <= len(data)):
        return False
    actual = (
        "sha256:"
        + hashlib.sha256(data[anchor.start_byte : anchor.end_byte]).hexdigest()
    )
    return actual == anchor.content_hash


# Author: Le Hai Quy Bui
# Parameter:
# target_id: str - a symbol id or an unresolved call name
# by_id: dict[str, Symbol] - lookup from symbol id to Symbol
# Output:
# str - a readable Markdown label
# Description: known symbols are shown by their qualified name,
# while unresolved calls keep the raw name the code used.
def _neighbor_label(target_id: str, by_id: dict[str, Symbol]) -> str:
    symbol = by_id.get(target_id)
    return f"`{symbol.qualname}`" if symbol else f"`{target_id}`"


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the full slice graph, used to find call relationships
# root: Path - the project directory, used to read source code
# target: Symbol - the symbol the user asked for
# kept: list[tuple[Symbol, int]] - symbols that fit in the budget
# skipped: list[tuple[Symbol, int]] - symbols left out by the budget
# depth: int - how many graph hops we searched
# budget: int - the token budget the user asked for
# Output:
# str - a human-friendly Markdown report
# Description: build a small header, then show each kept symbol with its
# location, exact source code, the functions it calls, and the functions
# that call it. At the end, list any symbols that were skipped by the budget.
def render_markdown(
    graph: Graph,
    root: Path,
    target: Symbol,
    kept: list[tuple[Symbol, int]],
    skipped: list[tuple[Symbol, int]],
    depth: int,
    budget: int,
) -> str:
    by_id = {symbol.id: symbol for symbol in graph.symbols}
    used_tokens = sum(estimate_tokens(symbol) for symbol, _ in kept)
    lines = [
        f"# Slice: `{target.qualname}`",
        "",
        f"- Symbol: `{target.id}`",
        f"- Depth: {depth}",
        f"- Budget: {budget} tokens (used ~{used_tokens})",
        "",
    ]

    for symbol, distance in kept:
        line = symbol_line(root, symbol)
        lines.append(
            f"## `{symbol.qualname}` — `{symbol.file}:{line}` (distance {distance})"
        )
        lines.append("")
        lines.append("```python")
        lines.append(read_source(root, symbol).rstrip("\n"))
        lines.append("```")
        lines.append("")
        calls = []
        for edge in graph.edges:
            if edge.kind != "calls" or edge.source != symbol.id:
                continue
            label = _neighbor_label(edge.target, by_id)
            if not edge.resolved:
                label += " (unresolved)"
            calls.append(label)
        called_by = [
            _neighbor_label(edge.source, by_id)
            for edge in graph.edges
            if edge.kind == "calls" and edge.target == symbol.id and edge.resolved
        ]
        if calls:
            lines.append(f"**Calls:** {', '.join(calls)}")
        if called_by:
            lines.append(f"**Called by:** {', '.join(called_by)}")
        lines.append("")

    if skipped:
        lines.append(f"## Skipped ({len(skipped)} over budget)")
        lines.append("")
        for symbol, distance in skipped:
            lines.append(
                f"- `{symbol.qualname}` — `{symbol.file}` (distance {distance})"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory, used to read source code
# target: Symbol - the symbol the user asked for
# kept: list[tuple[Symbol, int]] - symbols that fit in the budget
# skipped: list[tuple[Symbol, int]] - symbols left out by the budget
# anchors: list[Anchor] - anchors for the kept symbols
# depth: int - how many graph hops we searched
# budget: int - the token budget the user asked for
# Output:
# dict - a JSON-serializable slice result
# Description: turn the slice into plain data for --json output.
# Each kept symbol gets its normal fields plus distance, source, and anchor.
# Skipped symbols are listed by id, qualname, and distance only.
def slice_to_dict(
    root: Path,
    target: Symbol,
    kept: list[tuple[Symbol, int]],
    skipped: list[tuple[Symbol, int]],
    anchors: list[Anchor],
    depth: int,
    budget: int,
) -> dict:
    anchors_by_id = {anchor.symbol_id: anchor for anchor in anchors}
    return {
        "target": target.id,
        "depth": depth,
        "budget": budget,
        "used_tokens": sum(estimate_tokens(symbol) for symbol, _ in kept),
        "symbols": [
            {
                **symbol.to_dict(),
                "distance": distance,
                "source": read_source(root, symbol),
                "anchor": anchors_by_id[symbol.id].to_dict(),
            }
            for symbol, distance in kept
        ],
        "skipped": [
            {"id": symbol.id, "qualname": symbol.qualname, "distance": distance}
            for symbol, distance in skipped
        ],
    }
