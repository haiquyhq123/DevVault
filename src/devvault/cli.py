import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analyze import analyze_directory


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
    return parser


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

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
