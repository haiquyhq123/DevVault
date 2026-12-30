from devvault.analyze import analyze_directory
from devvault.models import Edge, Graph, Symbol
from devvault.notebook import dependency_order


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
