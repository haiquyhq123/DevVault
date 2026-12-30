from pathlib import Path

import nbformat

from devvault.analyze import analyze_directory
from devvault.cli import main
from devvault.models import Edge, Graph, Symbol
from devvault.notebook import dependency_order

ROOT = Path(__file__).resolve().parents[1]


def make_symbol(name: str) -> Symbol:
    return Symbol(
        id=f"mod.py::{name}",
        name=name,
        qualname=name,
        kind="function",
        file="mod.py",
        start_byte=0,
        end_byte=10,
        content_hash="sha256:test",
    )


def test_dependency_order_puts_dependencies_before_callers(tiny_shop_graph):
    target_names = {"process_order", "calculate_total", "apply_discount"}
    symbols = [
        symbol for symbol in tiny_shop_graph.symbols if symbol.qualname in target_names
    ]

    ordered = dependency_order(tiny_shop_graph, list(reversed(symbols)))

    assert [symbol.id for symbol in ordered] == [
        "orders.py::apply_discount",
        "orders.py::calculate_total",
        "orders.py::process_order",
    ]


def test_dependency_order_follows_call_chain(tmp_path):
    (tmp_path / "chain.py").write_text(
        "def a():\n    b()\n\n\ndef b():\n    c()\n\n\ndef c():\n    return 1\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)

    ordered = dependency_order(graph, graph.symbols)

    assert [symbol.qualname for symbol in ordered] == ["c", "b", "a"]


def test_dependency_order_keeps_only_given_symbols(tiny_shop_graph):
    keep = {"orders.py::process_order", "orders.py::calculate_total"}
    symbols = [symbol for symbol in tiny_shop_graph.symbols if symbol.id in keep]

    ordered = dependency_order(tiny_shop_graph, symbols)

    assert [symbol.id for symbol in ordered] == [
        "orders.py::calculate_total",
        "orders.py::process_order",
    ]


def test_dependency_order_handles_cycles(tmp_path):
    (tmp_path / "cycle.py").write_text(
        "def a():\n    b()\n\n\ndef b():\n    a()\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)

    ordered = dependency_order(graph, graph.symbols)

    assert len(ordered) == 2
    assert {symbol.id for symbol in ordered} == {"cycle.py::a", "cycle.py::b"}


def test_dependency_order_ignores_unresolved_and_non_call_edges():
    a = make_symbol("a")
    b = make_symbol("b")
    graph = Graph(
        symbols=[a, b],
        edges=[
            Edge("mod.py::a", "mod.py::b", kind="calls", resolved=False),
            Edge("mod.py::a", "mod.py::b", kind="imports", resolved=True),
        ],
    )

    ordered = dependency_order(graph, [a, b])

    assert [symbol.id for symbol in ordered] == ["mod.py::a", "mod.py::b"]


def test_dependency_order_with_no_symbols_is_empty(tiny_shop_graph):
    assert dependency_order(tiny_shop_graph, []) == []


def test_notebook_command_writes_valid_structure_and_anchors(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "notebooks" / "process_order.ipynb"

    exit_code = main(
        ["notebook", "process_order", "examples/tiny_shop", "--out", str(out)]
    )

    assert exit_code == 0
    nb = nbformat.read(str(out), as_version=4)
    nbformat.validate(nb)
    assert nb.metadata["kernelspec"]["name"] == "python3"

    markdown = "\n".join(
        cell.source for cell in nb.cells if cell.cell_type == "markdown"
    )
    assert "DevVault notebook" in markdown
    assert "examples/tiny_shop/orders.py" in markdown
    assert "What this does" in markdown
    assert "devvault merge" in markdown

    setup = next(
        cell
        for cell in nb.cells
        if cell.cell_type == "code" and "sys.path.insert" in cell.source
    )
    assert "examples/tiny_shop" in setup.source

    try_it = next(
        cell
        for cell in nb.cells
        if cell.cell_type == "code" and "orders.process_order" in cell.source
    )
    assert "User" in try_it.source

    symbol_cells = [cell for cell in nb.cells if "devvault" in cell.metadata]
    qualnames = [cell.metadata["devvault"]["qualname"] for cell in symbol_cells]
    assert qualnames == ["apply_discount", "calculate_total", "process_order"]

    required_fields = {
        "symbol_id",
        "file",
        "qualname",
        "start_byte",
        "end_byte",
        "base_commit_sha",
        "content_hash",
        "original_source_hash",
    }
    for cell in symbol_cells:
        metadata = cell.metadata["devvault"]
        assert required_fields <= set(metadata)
        assert metadata["file"] == "examples/tiny_shop/orders.py"
        assert metadata["original_source_hash"] == metadata["content_hash"]
        assert len(metadata["base_commit_sha"]) == 40
        assert cell.source.startswith("def ")


def test_notebook_command_executes_in_fresh_kernel(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "process_order.ipynb"

    exit_code = main(
        [
            "notebook",
            "process_order",
            "examples/tiny_shop",
            "--out",
            str(out),
            "--execute",
        ]
    )

    assert exit_code == 0
    nb = nbformat.read(str(out), as_version=4)
    nbformat.validate(nb)

    code_cells = [cell for cell in nb.cells if cell.cell_type == "code"]
    assert all(cell.execution_count is not None for cell in code_cells)

    outputs = [output for cell in code_cells for output in cell.get("outputs", [])]
    assert not [o for o in outputs if o.get("output_type") == "error"]
    text = "".join(
        output.get("text", "")
        for output in outputs
        if output.get("output_type") == "stream"
    )
    assert "member:" in text
    assert "non-member:" in text
    assert "22.5" in text
    assert "25.0" in text


def test_notebook_command_unknown_symbol_returns_error(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "missing.ipynb"

    exit_code = main(
        ["notebook", "no_such_symbol", "examples/tiny_shop", "--out", str(out)]
    )

    assert exit_code == 1
    assert "not found" in capsys.readouterr().err
    assert not out.exists()
