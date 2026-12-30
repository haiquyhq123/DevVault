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


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory that was analyzed
# target: Symbol - the symbol whose function the Try it cell will call
# Output:
# str - a POSIX path from the current working directory to the source folder
# Description: import_path_for finds the folder that contains the target's
# Python file. The notebook setup cell adds this folder to sys.path so
# "import orders" works. Using a relative path keeps the notebook portable
# when it is run from the repository root (for example "examples/tiny_shop").
def import_path_for(root: Path, target: Symbol) -> str:
    source_dir = (root / target.file).parent.resolve()
    return Path(os.path.relpath(source_dir, Path.cwd())).as_posix()


# Author: Le Hai Quy Bui
# Parameter:
# source: str - the exact source text placed inside a code cell
# Output:
# str - "sha256:" followed by the fingerprint of the source text
# Description: _hash_source fingerprints a notebook code cell's original
# code. Phase 7 will compare this stored hash with the cell's current source
# to know whether the cell was edited. It equals Symbol.content_hash when the
# cell text is the exact source slice.
def _hash_source(source: str) -> str:
    return "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory used to find the target's line number
# target: Symbol - the main symbol the notebook was generated for
# anchor: Anchor - saved file location and git commit for that symbol
# Output:
# str - Markdown text for the notebook's first cell
# Description: _header_source builds the title cell. It shows the symbol,
# source file and line, base commit, creation date, and the instruction to
# edit a function cell and then run the Apply edits cell at the end.
def _header_source(root: Path, target: Symbol, anchor: Anchor) -> str:
    line = symbol_line(root, target)
    commit = anchor.base_commit_sha or "(not a git repository)"
    return (
        f"# DevVault notebook: `{target.qualname}`\n\n"
        f"- Symbol: `{target.id}`\n"
        f"- Source: `{anchor.file}:{line}`\n"
        f"- Base commit: `{commit}`\n"
        f"- Created: {date.today().isoformat()}\n\n"
        "Instructions: edit a function cell, re-run that cell, then run its "
        "**Apply edits** cell at the end. Re-run the example cell after it to "
        "see the change. Example cells run inside `safe_mode()`, which blocks "
        "network and database calls.\n"
    )


# Author: Le Hai Quy Bui
# Parameter:
# import_path: str - the folder path that must be added to Python's import path
# Output:
# str - Python code for the setup code cell
# Description: _setup_source creates the second cell. The kernel runs from
# the repository root, so this cell turns the relative source folder into an
# absolute path and inserts it into sys.path. That makes "import orders" work.
# If the folder is missing, the cell raises a clear error so a bad working
# directory is never hidden behind a confusing ImportError.
def _setup_source(import_path: str) -> str:
    return (
        "import sys\n"
        "from pathlib import Path\n\n"
        f"import_path = Path({import_path!r})\n"
        "source_root = None\n"
        "for base in (Path.cwd(), *Path.cwd().parents):\n"
        "    candidate = (base / import_path).resolve()\n"
        "    if candidate.is_dir():\n"
        "        source_root = candidate\n"
        "        break\n"
        "if source_root is None:\n"
        '    raise FileNotFoundError(f"Source root not found: {import_path}")\n'
        "if str(source_root) not in sys.path:\n"
        "    sys.path.insert(0, str(source_root))\n"
    )


# Author: Le Hai Quy Bui
# Parameter:
# target: Symbol - the main symbol the notebook will demonstrate
# Output:
# str - Python code for the Try it code cell
# Description: _try_it_source builds the example call cell. For tiny_shop's
# process_order it imports the real orders module and calls the function with
# a member and a non-member, proving the whole notebook runs. For any other
# symbol it imports the right module and prints the function object as a safe
# placeholder. Only tiny_shop needs a real call for the MVP. Every example
# runs inside safe_mode() so accidental network or database calls are blocked.
def _try_it_source(target: Symbol) -> str:
    module = Path(target.file).stem
    if module == "orders" and target.name == "process_order":
        return (
            "from devvault.safe_mode import safe_mode\n\n"
            "with safe_mode():\n"
            "    import orders\n"
            "    from users import User\n\n"
            "    items = [\n"
            "        {'price': 10.0, 'qty': 2},\n"
            "        {'price': 5.0, 'qty': 1},\n"
            "    ]\n"
            "    print('member:', orders.process_order(items, User('Ada', True)))\n"
            "    print('non-member:', orders.process_order(items, User('Bob', False)))\n"
        )
    return (
        "from devvault.safe_mode import safe_mode\n"
        "import importlib\n\n"
        "with safe_mode():\n"
        f"    module = importlib.import_module({module!r})\n"
        "    try:\n"
        f"        print(module.{target.qualname})\n"
        "    except AttributeError:\n"
        "        print('Defined in module:', module.__name__)\n"
    )


# Author: Le Hai Quy Bui
# Parameter:
# target: Symbol - the main symbol the notebook was built for
# symbols: list[Symbol] - the kept slice symbols in dependency order
# Output:
# list[Symbol] - the top-level functions that can get Apply edits cells
# Description: editable_symbols selects the cells that hot-patching can
# handle in this version: top-level functions in the same folder as the target.
# The setup cell adds that folder to sys.path, so "import <file stem>" works.
# Methods, classes, and nested functions stay read-only for now.
def editable_symbols(target: Symbol, symbols: list[Symbol]) -> list[Symbol]:
    target_dir = Path(target.file).parent
    return [
        symbol
        for symbol in symbols
        if symbol.kind == "function"
        and "." not in symbol.qualname
        and Path(symbol.file).parent == target_dir
    ]


# Author: Le Hai Quy Bui
# Parameter:
# symbol: Symbol - a top-level function symbol from the notebook slice
# Output:
# str - Python code for that function's Apply edits cell
# Description: _apply_source builds the code that patches the real module
# function with the notebook-defined function of the same name. The notebook
# name refers to the cell that the reader edited and re-ran; install replaces
# the module function's code object in place.
def _apply_source(symbol: Symbol) -> str:
    module = Path(symbol.file).stem
    return (
        "from devvault.hotpatch import install\n\n"
        f"install({module!r}, {symbol.qualname!r}, {symbol.name})\n"
        f"print('Patched {module}.{symbol.qualname} in place.')\n"
    )


# Author: Le Hai Quy Bui
# Parameter:
# editable: list[Symbol] - the symbols that received Apply edits cells
# Output:
# str - Markdown text that introduces the Apply edits section
# Description: _apply_edits_markdown explains the edit -> re-run -> apply
# workflow and lists the editable top-level functions. When nothing is
# editable it says so plainly instead of leaving an empty section.
def _apply_edits_markdown(editable: list[Symbol]) -> str:
    if not editable:
        return (
            "## Apply edits\n\n"
            "No top-level function in this slice is editable in this version.\n"
        )
    names = ", ".join(f"`{symbol.name}`" for symbol in editable)
    return (
        "## Apply edits\n\n"
        f"Editable top-level functions: {names}.\n\n"
        "Edit a function cell above and re-run that cell. Then run its "
        "**Apply edits** cell below: it calls `devvault.hotpatch.install` to "
        "replace the function's code in memory, leaving the `.py` file on disk "
        "unchanged. The final cell runs the example again to show the change.\n"
    )


# Author: Le Hai Quy Bui
# Parameter:
# root: Path - the project directory used to read source and line numbers
# target: Symbol - the main symbol the notebook is built around
# symbols: list[Symbol] - kept slice symbols sorted so dependencies come first
# anchors: list[Anchor] - anchors for the kept symbols, matched by symbol id
# import_path: str - relative source folder used by the setup cell
# notebook_path: Path - output path shown in the footer merge command
# Output:
# NotebookNode - a complete nbformat notebook ready to write and execute
# Description: build_notebook creates the cells in order: the Markdown
# header, setup code cell, one Markdown heading and code cell per symbol in
# dependency order, a "What this does" placeholder, the Try it code cell, the
# Apply edits section with one cell per editable function plus a final check
# cell, and the merge footer. Each symbol code cell stores its anchor under
# metadata["devvault"] plus original_source_hash so later phases can find
# edits and verify whether the source file is still unchanged.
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

    editable = editable_symbols(target, symbols)
    cells.append(nbformat.v4.new_markdown_cell(_apply_edits_markdown(editable)))
    for symbol in editable:
        cells.append(nbformat.v4.new_code_cell(_apply_source(symbol)))
    if editable:
        cells.append(
            nbformat.v4.new_code_cell(
                "# Re-run after applying edits to see the patched behavior.\n"
                + _try_it_source(target)
            )
        )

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


# Author: Le Hai Quy Bui
# Parameter:
# notebook: NotebookNode - the notebook object to save
# path: Path - where the .ipynb file should be written
# Output:
# None - writes the file and creates any missing parent folders
# Description: write_notebook saves the notebook as version 4 JSON. It also
# creates folders such as notebooks/ so the command works on a fresh checkout.
def write_notebook(notebook: nbformat.NotebookNode, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(notebook, str(path))


# Author: Le Hai Quy Bui
# Parameter:
# path: Path - the .ipynb file to execute in place
# cwd: Path - working directory for the fresh kernel, usually the repo root
# Output:
# None - runs every cell and writes the outputs back into the file
# Description: execute_notebook reads the notebook, starts a new Python 3
# kernel, runs all cells from top to bottom, and saves the executed notebook.
# Passing cwd through resources lets the setup cell resolve paths like
# "examples/tiny_shop". If a cell fails, nbclient raises CellExecutionError
# and the CLI reports it as an error instead of silently swallowing it.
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
