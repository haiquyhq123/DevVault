import json
from dataclasses import replace
from pathlib import Path

from devvault.analyze import analyze_directory
from devvault.models import Anchor
from devvault.slice import (
    apply_budget,
    collect_slice,
    estimate_tokens,
    filter_tests,
    find_symbol,
    find_symbol_candidates,
    make_anchors,
    render_markdown,
    verify_anchor,
)

ROOT = Path(__file__).resolve().parents[1]
SLICE_GOLDEN = Path(__file__).resolve().parent / "golden" / "process_order_slice.json"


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


def test_collect_slice_returns_target_and_neighbors(tiny_shop_graph):
    result = collect_slice(tiny_shop_graph, "orders.py::process_order", depth=1)
    print(result)
    distances = {symbol.id: distance for symbol, distance in result}

    assert distances["orders.py::process_order"] == 0
    assert distances["orders.py::calculate_total"] == 1
    assert distances["orders.py::apply_discount"] == 1


def test_collect_slice_depth_zero_returns_only_target(tiny_shop_graph):
    result = collect_slice(tiny_shop_graph, "orders.py::process_order", depth=0)

    assert [symbol.id for symbol, _ in result] == ["orders.py::process_order"]


def test_collect_slice_unknown_target_returns_empty(tiny_shop_graph):
    assert collect_slice(tiny_shop_graph, "orders.py::does_not_exist") == []


def test_collect_slice_handles_cycles(tmp_path):
    (tmp_path / "cycle.py").write_text(
        "def a():\n    b()\n\n\ndef b():\n    a()\n",
        encoding="utf-8",
    )
    graph = analyze_directory(tmp_path)

    result = collect_slice(graph, "cycle.py::a", depth=5)

    assert [(symbol.qualname, distance) for symbol, distance in result] == [
        ("a", 0),
        ("b", 1),
    ]


def test_find_symbol_candidates_lists_ambiguous_matches(tmp_path):
    (tmp_path / "a.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def helper():\n    return 2\n", encoding="utf-8")
    graph = analyze_directory(tmp_path)

    candidates = find_symbol_candidates(graph, "helper")

    assert {candidate.id for candidate in candidates} == {
        "a.py::helper",
        "b.py::helper",
    }


def test_filter_tests_hides_test_symbols_by_default(tiny_shop_graph):
    filtered = filter_tests(tiny_shop_graph, include_tests=False)

    assert all("test_orders.py" not in symbol.file for symbol in filtered.symbols)

    with_tests = filter_tests(tiny_shop_graph, include_tests=True)
    assert any("test_orders.py" in symbol.file for symbol in with_tests.symbols)


def test_apply_budget_stops_when_budget_is_full(tiny_shop_graph):
    entries = collect_slice(tiny_shop_graph, "orders.py::process_order", depth=1)
    target_tokens = estimate_tokens(entries[0][0])

    kept, skipped = apply_budget(entries, target_tokens)

    assert [symbol.id for symbol, _ in kept] == ["orders.py::process_order"]
    assert len(skipped) == len(entries) - 1


def test_apply_budget_respects_boundary(tiny_shop_graph):
    entries = collect_slice(tiny_shop_graph, "orders.py::process_order", depth=1)
    budget = sum(estimate_tokens(symbol) for symbol, _ in entries[:2])

    kept, _ = apply_budget(entries, budget)

    assert len(kept) == 2
    assert sum(estimate_tokens(symbol) for symbol, _ in kept) <= budget


def test_process_order_slice_matches_golden(tiny_shop_graph):
    golden = json.loads(SLICE_GOLDEN.read_text(encoding="utf-8"))
    target = find_symbol(tiny_shop_graph, golden["target"])
    assert target is not None
    graph = filter_tests(tiny_shop_graph, include_tests=False)
    entries = collect_slice(graph, target.id, depth=golden["depth"])
    kept, skipped = apply_budget(entries, golden["budget"])

    assert [
        {
            "id": symbol.id,
            "distance": distance,
            "tokens": estimate_tokens(symbol),
        }
        for symbol, distance in kept
    ] == golden["symbols"]
    assert sum(estimate_tokens(symbol) for symbol, _ in kept) == golden["used_tokens"]
    assert skipped == []


def test_apply_budget_zero_skips_everything(tiny_shop_graph):
    entries = collect_slice(tiny_shop_graph, "orders.py::process_order", depth=1)

    kept, skipped = apply_budget(entries, 0)

    assert kept == []
    assert skipped == entries


def test_verify_anchor_accepts_fresh_and_rejects_wrong_hash(
    tiny_shop_path, tiny_shop_graph
):
    symbol = find_symbol(tiny_shop_graph, "orders.py::process_order")
    assert symbol is not None
    anchor = make_anchors(tiny_shop_path, [symbol])[0]

    assert verify_anchor(ROOT, anchor) is True
    assert verify_anchor(ROOT, replace(anchor, content_hash="sha256:0")) is False
    assert verify_anchor(ROOT, replace(anchor, end_byte=anchor.end_byte + 1)) is False


def test_verify_anchor_detects_changed_file(tmp_path):
    (tmp_path / "mod.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    symbol = analyze_directory(tmp_path).symbols[0]
    anchor = Anchor(
        symbol_id=symbol.id,
        file=symbol.file,
        qualname=symbol.qualname,
        start_byte=symbol.start_byte,
        end_byte=symbol.end_byte,
        base_commit_sha="",
        content_hash=symbol.content_hash,
    )
    assert verify_anchor(tmp_path, anchor) is True

    (tmp_path / "mod.py").write_text("def f():\n    return 2\n", encoding="utf-8")

    assert verify_anchor(tmp_path, anchor) is False


def test_make_anchors_includes_complete_anchor(tiny_shop_path, tiny_shop_graph):
    symbol = find_symbol(tiny_shop_graph, "orders.py::process_order")
    assert symbol is not None

    anchor = make_anchors(tiny_shop_path, [symbol])[0]

    assert anchor.symbol_id == "orders.py::process_order"
    assert anchor.file.endswith("examples/tiny_shop/orders.py")
    assert anchor.qualname == "process_order"
    assert anchor.start_byte == symbol.start_byte
    assert anchor.end_byte == symbol.end_byte
    assert anchor.content_hash == symbol.content_hash
    assert len(anchor.base_commit_sha) == 40


def test_render_markdown_includes_source_and_call_lists(
    tiny_shop_path, tiny_shop_graph
):
    target = find_symbol(tiny_shop_graph, "orders.py::process_order")
    assert target is not None
    graph = filter_tests(tiny_shop_graph, include_tests=False)
    entries = collect_slice(graph, target.id, depth=1)
    kept, skipped = apply_budget(entries, 4000)

    output = render_markdown(
        graph, tiny_shop_path, target, kept, skipped, depth=1, budget=4000
    )

    assert "def process_order" in output
    assert "**Calls:**" in output
    assert "`calculate_total`" in output
