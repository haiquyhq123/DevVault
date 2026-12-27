import json

from devvault.cli import main


def test_cli_analyze_writes_graph_json(tmp_path, tiny_shop_path):
    out = tmp_path / "graph.json"

    exit_code = main(["analyze", str(tiny_shop_path), "--out", str(out)])

    assert exit_code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "symbols" in data and "edges" in data
    symbol_ids = {symbol["id"] for symbol in data["symbols"]}
    assert "orders.py::process_order" in symbol_ids
    assert any(edge["from"] == "orders.py::process_order" for edge in data["edges"])


def test_cli_analyze_missing_directory_returns_error(tmp_path):
    assert main(["analyze", str(tmp_path / "missing")]) == 1
