from pathlib import Path

import nbformat

from devvault.analyze import analyze_directory
from devvault.cli import main
from devvault.models import Edge, Graph, Symbol
from devvault.notebook import dependency_order, execute_notebook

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


def test_notebook_command_budget_too_small_returns_clear_error(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "too_small.ipynb"

    exit_code = main(
        [
            "notebook",
            "process_order",
            "examples/tiny_shop",
            "--out",
            str(out),
            "--budget",
            "1",
        ]
    )

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "too small" in err
    assert "process_order" in err
    assert not out.exists()


def test_notebook_executes_when_kernel_cwd_is_not_repo_root(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "process_order.ipynb"
    exit_code = main(
        ["notebook", "process_order", "examples/tiny_shop", "--out", str(out)]
    )
    assert exit_code == 0

    notebook_dir = ROOT / "notebooks"
    notebook_dir.mkdir(exist_ok=True)
    execute_notebook(out, notebook_dir)

    nb = nbformat.read(str(out), as_version=4)
    text = "".join(
        output.get("text", "")
        for cell in nb.cells
        if cell.cell_type == "code"
        for output in cell.get("outputs", [])
        if output.get("output_type") == "stream"
    )
    assert "member:" in text
    assert "22.5" in text


def test_notebook_executes_for_nested_function_symbol(tmp_path, monkeypatch):
    project = tmp_path / "nested_project"
    project.mkdir()
    (project / "nest.py").write_text(
        "def outer(x):\n    def inner(y):\n        return x + y\n    return inner\n",
        encoding="utf-8",
    )
    out = tmp_path / "inner.ipynb"
    monkeypatch.chdir(ROOT)

    exit_code = main(
        ["notebook", "inner", str(project), "--out", str(out), "--execute"]
    )

    assert exit_code == 0
    nb = nbformat.read(str(out), as_version=4)
    assert not [
        output
        for cell in nb.cells
        if cell.cell_type == "code"
        for output in cell.get("outputs", [])
        if output.get("output_type") == "error"
    ]


def test_notebook_has_apply_edits_cells_for_top_level_functions(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "process_order.ipynb"
    exit_code = main(
        ["notebook", "process_order", "examples/tiny_shop", "--out", str(out)]
    )
    assert exit_code == 0

    nb = nbformat.read(str(out), as_version=4)
    markdown = "\n".join(
        cell.source for cell in nb.cells if cell.cell_type == "markdown"
    )
    assert "Apply edits" in markdown

    apply_cells = [
        cell
        for cell in nb.cells
        if cell.cell_type == "code"
        and "from devvault.hotpatch import install" in cell.source
    ]
    assert len(apply_cells) == 3
    for name in ("apply_discount", "calculate_total", "process_order"):
        assert any(
            f"install('orders', '{name}', {name})" in cell.source
            for cell in apply_cells
        )


def test_edited_function_changes_real_module_behavior(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "process_order.ipynb"
    assert (
        main(["notebook", "process_order", "examples/tiny_shop", "--out", str(out)])
        == 0
    )

    orders_path = ROOT / "examples" / "tiny_shop" / "orders.py"
    original_orders = orders_path.read_bytes()

    nb = nbformat.read(str(out), as_version=4)
    cell = next(
        cell
        for cell in nb.cells
        if cell.metadata.get("devvault", {}).get("qualname") == "apply_discount"
    )
    cell.source = (
        "def apply_discount(total: float, user) -> float:\n"
        "    return round(total * 0.5, 2)\n"
    )
    nbformat.write(nb, str(out))

    execute_notebook(out, Path.cwd())

    nb = nbformat.read(str(out), as_version=4)
    text = "".join(
        output.get("text", "")
        for cell in nb.cells
        if cell.cell_type == "code"
        for output in cell.get("outputs", [])
        if output.get("output_type") == "stream"
    )
    assert "22.5" in text
    assert "12.5" in text
    assert orders_path.read_bytes() == original_orders


def test_notebook_try_it_cells_use_safe_mode(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "process_order.ipynb"
    assert (
        main(["notebook", "process_order", "examples/tiny_shop", "--out", str(out)])
        == 0
    )

    nb = nbformat.read(str(out), as_version=4)
    try_it_cells = [
        cell
        for cell in nb.cells
        if cell.cell_type == "code" and "print('member:'" in cell.source
    ]
    assert len(try_it_cells) == 2
    for cell in try_it_cells:
        assert "from devvault.safe_mode import safe_mode" in cell.source
        assert "with safe_mode():" in cell.source


def test_generated_notebook_safe_mode_blocks_side_effect(tmp_path, monkeypatch, capsys):
    project = tmp_path / "danger_shop"
    project.mkdir()
    (project / "users.py").write_text(
        "class User:\n"
        "    def __init__(self, name, is_member=False):\n"
        "        self.name = name\n"
        "        self.is_member = is_member\n",
        encoding="utf-8",
    )
    (project / "orders.py").write_text(
        "def process_order(items, user):\n    import socket\n    socket.socket()\n",
        encoding="utf-8",
    )
    out = tmp_path / "danger.ipynb"
    monkeypatch.chdir(ROOT)

    exit_code = main(
        [
            "notebook",
            "process_order",
            str(project),
            "--out",
            str(out),
            "--execute",
        ]
    )

    assert exit_code == 1
    assert "safe mode blocked network access" in capsys.readouterr().err
