import hashlib
import json
from pathlib import Path

from devvault.analyze import analyze_directory

GOLDEN = Path(__file__).resolve().parent / "golden" / "tiny_shop_graph.json"


def test_analyze_finds_symbols_in_tiny_shop(tiny_shop_graph):
    by_id = {symbol.id: symbol for symbol in tiny_shop_graph.symbols}

    assert "orders.py::process_order" in by_id
    assert by_id["orders.py::process_order"].kind == "function"
    assert by_id["orders.py::calculate_total"].kind == "function"
    assert by_id["orders.py::apply_discount"].kind == "function"
    assert by_id["users.py::User"].kind == "class"
    assert by_id["users.py::User"].file == "users.py"
    assert by_id["orders.py::process_order"].qualname == "process_order"


def test_analyze_finds_resolved_call_edges(tiny_shop_graph):
    edges = {
        (edge.source, edge.target) for edge in tiny_shop_graph.edges if edge.resolved
    }

    assert ("orders.py::process_order", "orders.py::calculate_total") in edges
    assert ("orders.py::process_order", "orders.py::apply_discount") in edges


def test_symbol_source_matches_anchor_and_hash(tiny_shop_graph, tiny_shop_path):
    symbol = next(
        s for s in tiny_shop_graph.symbols if s.id == "orders.py::process_order"
    )
    data = (tiny_shop_path / symbol.file).read_bytes()
    source_bytes = data[symbol.start_byte : symbol.end_byte]

    assert source_bytes.decode("utf-8").startswith("def process_order(")
    expected_hash = hashlib.sha256(source_bytes).hexdigest()
    assert symbol.content_hash == f"sha256:{expected_hash}"


def test_class_symbol_includes_its_decorator(tiny_shop_graph, tiny_shop_path):
    symbol = next(s for s in tiny_shop_graph.symbols if s.id == "users.py::User")
    source = (tiny_shop_path / symbol.file).read_bytes()[
        symbol.start_byte : symbol.end_byte
    ]
    assert source.decode("utf-8").startswith("@dataclass\nclass User:")


def test_analyze_deduplicates_repeated_calls(tmp_path):
    (tmp_path / "mod.py").write_text(
        "def helper():\n    return 1\n\n\ndef run():\n    helper()\n    helper()\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)
    call_edges = [
        edge
        for edge in graph.edges
        if edge.source == "mod.py::run" and edge.target == "mod.py::helper"
    ]

    assert len(call_edges) == 1


def test_analyze_skips_excluded_directories(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text(
        "def visible():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "hidden.py").write_text(
        "def hidden():\n    return 1\n", encoding="utf-8"
    )

    graph = analyze_directory(tmp_path)

    assert [symbol.id for symbol in graph.symbols] == ["pkg/mod.py::visible"]


def test_methods_get_qualified_names_and_method_kind(tmp_path):
    (tmp_path / "shop.py").write_text(
        "# emoji: \U0001f6d2\nclass Order:\n    def total(self):\n        return 1\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)
    symbol = next(s for s in graph.symbols if s.id == "shop.py::Order.total")
    source = (tmp_path / "shop.py").read_bytes()[symbol.start_byte : symbol.end_byte]

    assert symbol.kind == "method"
    assert symbol.qualname == "Order.total"
    assert source.decode("utf-8") == "def total(self):\n        return 1"


def test_unresolved_calls_are_kept_marked_false(tmp_path):
    (tmp_path / "mod.py").write_text(
        "def greet():\n    print('hi')\n    return 1\n", encoding="utf-8"
    )
    graph = analyze_directory(tmp_path)
    print_edges = [
        edge
        for edge in graph.edges
        if edge.source == "mod.py::greet" and edge.target == "print"
    ]

    assert len(print_edges) == 1
    assert print_edges[0].resolved is False


def test_empty_directory_and_broken_files_do_not_crash(tmp_path):
    assert analyze_directory(tmp_path).symbols == []
    (tmp_path / "broken.py").write_text("def oops(:\n", encoding="utf-8")
    graph = analyze_directory(tmp_path)
    assert graph.symbols == []
    assert graph.edges == []


def test_analyze_matches_golden_graph(tiny_shop_graph):
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))

    assert tiny_shop_graph.to_dict() == expected


def test_analyze_is_deterministic(tiny_shop_path, tiny_shop_graph):
    assert analyze_directory(tiny_shop_path).to_dict() == tiny_shop_graph.to_dict()


def test_nested_function_gets_qualified_name(tmp_path):
    (tmp_path / "mod.py").write_text(
        "def outer():\n    def inner():\n        return 1\n    return inner\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)
    nested = next(s for s in graph.symbols if s.qualname == "outer.inner")

    assert nested.id == "mod.py::outer.inner"
    assert nested.kind == "function"
    source = (tmp_path / "mod.py").read_bytes()[nested.start_byte : nested.end_byte]
    assert source.decode("utf-8").startswith("def inner():")


def test_ambiguous_call_is_unresolved(tmp_path):
    (tmp_path / "a.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def helper():\n    return 2\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("def run():\n    helper()\n", encoding="utf-8")
    graph = analyze_directory(tmp_path)
    edge = next(
        e for e in graph.edges if e.source == "c.py::run" and e.target == "helper"
    )

    assert edge.resolved is False
