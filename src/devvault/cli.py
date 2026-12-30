import argparse
import json
import sys
from pathlib import Path

from nbclient.exceptions import CellExecutionError, CellTimeoutError

from . import __version__
from .analyze import analyze_directory
from .models import Graph, Symbol
from .notebook import (
    build_notebook,
    dependency_order,
    execute_notebook,
    import_path_for,
    write_notebook,
)
from .slice import (
    apply_budget,
    collect_slice,
    estimate_tokens,
    filter_tests,
    find_symbol_candidates,
    make_anchors,
    render_markdown,
    slice_to_dict,
    symbol_line,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devvault",
        description="A code-slicing and experimentation workbench.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )

    subparsers = parser.add_subparsers(dest="command")
    analyze = subparsers.add_parser(
        "analyze",
        help="Build a symbol and call graph for a Python project.",
    )
    analyze.add_argument(
        "path", nargs="?", default=".", help="Project directory (default: .)"
    )
    analyze.add_argument(
        "--out",
        type=Path,
        default=Path(".devvault/graph.json"),
        help="Where to write graph JSON (default: .devvault/graph.json)",
    )
    slice_parser = subparsers.add_parser(
        "slice",
        help="Extract a symbol and its call neighborhood within a token budget.",
    )
    slice_parser.add_argument("symbol", help="Symbol name or id to slice")
    slice_parser.add_argument(
        "path", nargs="?", default=".", help="Project directory (default: .)"
    )
    slice_parser.add_argument(
        "--depth", type=int, default=2, help="Call graph depth (default: 2)"
    )
    slice_parser.add_argument(
        "--budget",
        type=int,
        default=4000,
        help="Approximate token budget (default: 4000)",
    )
    slice_parser.add_argument(
        "--tests", action="store_true", help="Include symbols from test files"
    )
    slice_parser.add_argument(
        "--json", action="store_true", help="Print the slice as JSON"
    )
    notebook_parser = subparsers.add_parser(
        "notebook",
        help="Generate a runnable Jupyter notebook from a symbol slice.",
    )
    notebook_parser.add_argument(
        "symbol", help="Symbol name or id to turn into a notebook"
    )
    notebook_parser.add_argument(
        "path", nargs="?", default=".", help="Project directory (default: .)"
    )
    notebook_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output notebook path (default: notebooks/<name>.ipynb)",
    )
    notebook_parser.add_argument(
        "--depth", type=int, default=2, help="Call graph depth (default: 2)"
    )
    notebook_parser.add_argument(
        "--budget",
        type=int,
        default=4000,
        help="Approximate token budget (default: 4000)",
    )
    notebook_parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute the notebook in a fresh kernel after writing it",
    )
    return parser


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory used to show file:line candidates
# graph: Graph - the analyzed call graph that holds all symbols
# name: str - the symbol name or id typed by the user
# Output:
# Symbol | None - the single matching symbol, or None when none/ambiguous
# Description: _find_target uses find_symbol_candidates and prints the same
# helpful not-found or ambiguous messages for both the slice and notebook
# commands. It returns None on failure so the caller can return exit code 1.
def _find_target(root: Path, graph: Graph, name: str) -> Symbol | None:
    candidates = find_symbol_candidates(graph, name)
    if not candidates:
        print(f"devvault: symbol not found: {name}", file=sys.stderr)
        return None
    if len(candidates) > 1:
        print(f"devvault: ambiguous symbol: {name}", file=sys.stderr)
        print("Candidates:", file=sys.stderr)
        for candidate in candidates:
            line = symbol_line(root, candidate)
            print(
                f"  {candidate.file}:{line}: {candidate.qualname}",
                file=sys.stderr,
            )
        return None
    return candidates[0]


def _run_slice(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.is_dir():
        print(f"devvault: not a directory: {root}", file=sys.stderr)
        return 1
    if args.depth < 0:
        print("devvault: --depth must be >= 0", file=sys.stderr)
        return 1
    if args.budget < 0:
        print("devvault: --budget must be >= 0", file=sys.stderr)
        return 1

    graph = analyze_directory(root)
    target = _find_target(root, graph, args.symbol)
    if target is None:
        return 1

    slice_graph = filter_tests(graph, args.tests, keep_id=target.id)
    entries = collect_slice(slice_graph, target.id, depth=args.depth)
    kept, skipped = apply_budget(entries, args.budget)
    anchors = make_anchors(root, [symbol for symbol, _ in kept])

    if args.json:
        data = slice_to_dict(
            root,
            target,
            kept,
            skipped,
            anchors,
            args.depth,
            args.budget,
        )
        print(json.dumps(data, indent=2))
    else:
        print(
            render_markdown(
                slice_graph,
                root,
                target,
                kept,
                skipped,
                args.depth,
                args.budget,
            ),
            end="",
        )

    anchors_path = Path(".devvault/anchors.json")
    anchors_path.parent.mkdir(parents=True, exist_ok=True)
    anchors_path.write_text(
        json.dumps([anchor.to_dict() for anchor in anchors], indent=2) + "\n",
        encoding="utf-8",
    )
    return 0


# Author: Le Hai Quy Bui
# Parameter:
# args: argparse.Namespace - parsed arguments for the notebook command
# Output:
# int - 0 when the notebook is written/executed, 1 on error
# Description: _run_notebook reuses the slice pipeline to find the target,
# collect nearby symbols, apply the budget, and build anchors. It then sorts
# the kept symbols dependency-first, builds the notebook, writes it to the
# output path, and executes it in a fresh kernel when --execute is passed.
# Errors while executing are printed clearly and return exit code 1.
def _run_notebook(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.is_dir():
        print(f"devvault: not a directory: {root}", file=sys.stderr)
        return 1
    if args.depth < 0:
        print("devvault: --depth must be >= 0", file=sys.stderr)
        return 1
    if args.budget < 0:
        print("devvault: --budget must be >= 0", file=sys.stderr)
        return 1

    graph = analyze_directory(root)
    target = _find_target(root, graph, args.symbol)
    if target is None:
        return 1

    slice_graph = filter_tests(graph, False, keep_id=target.id)
    entries = collect_slice(slice_graph, target.id, depth=args.depth)
    kept, skipped = apply_budget(entries, args.budget)
    if all(symbol.id != target.id for symbol, _ in kept):
        print(
            f"devvault: budget {args.budget} is too small for {target.qualname} "
            f"(needs ~{estimate_tokens(target)} tokens)",
            file=sys.stderr,
        )
        return 1
    anchors = make_anchors(root, [symbol for symbol, _ in kept])
    ordered = dependency_order(slice_graph, [symbol for symbol, _ in kept])

    out = args.out or Path("notebooks") / f"{target.name}.ipynb"
    notebook = build_notebook(
        root,
        target,
        ordered,
        anchors,
        import_path_for(root, target),
        out,
    )
    write_notebook(notebook, out)
    print(f"Wrote {out} ({len(ordered)} symbols)")
    if skipped:
        print(f"Skipped {len(skipped)} symbols over budget")

    if args.execute:
        try:
            execute_notebook(out, Path.cwd())
        except (CellExecutionError, CellTimeoutError) as exc:
            print(f"devvault: notebook execution failed: {exc}", file=sys.stderr)
            return 1
        print(f"Executed {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "analyze":
        root = Path(args.path)
        if not root.is_dir():
            print(f"devvault: not a directory: {root}", file=sys.stderr)
            return 1

        graph = analyze_directory(root)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(graph.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        files = len({symbol.file for symbol in graph.symbols})
        print(
            f"Analyzed {files} files: {len(graph.symbols)} symbols, {len(graph.edges)} edges"
        )
        print(f"Wrote {args.out}")
        return 0

    if args.command == "slice":
        return _run_slice(args)

    if args.command == "notebook":
        return _run_notebook(args)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
