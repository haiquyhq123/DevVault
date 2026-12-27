from devvault.analyze import analyze_directory
from devvault.slice import find_symbol


def test_find_symbol_by_exact_id(tiny_shop_graph):
    symbol = find_symbol(tiny_shop_graph, "orders.py::process_order")

    assert symbol is not None
    assert symbol.id == "orders.py::process_order"


def test_find_symbol_by_qualname(tiny_shop_graph):
    symbol = find_symbol(tiny_shop_graph, "process_order")

    assert symbol is not None
    assert symbol.id == "orders.py::process_order"


def test_find_symbol_matches_method_by_short_name(tmp_path):
    (tmp_path / "shop.py").write_text(
        "class Order:\n    def total(self):\n        return 1\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)

    symbol = find_symbol(graph, "total")

    assert symbol is not None
    assert symbol.id == "shop.py::Order.total"
    assert symbol.qualname == "Order.total"


def test_find_symbol_returns_none_for_unknown_or_empty_name(tiny_shop_graph):
    assert find_symbol(tiny_shop_graph, "does_not_exist") is None
    assert find_symbol(tiny_shop_graph, "") is None


def test_find_symbol_returns_none_when_ambiguous(tmp_path):
    (tmp_path / "a.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def helper():\n    return 2\n", encoding="utf-8")
    graph = analyze_directory(tmp_path)

    assert find_symbol(graph, "helper") is None
