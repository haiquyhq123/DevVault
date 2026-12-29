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


def test_cli_slice_markdown_writes_anchors(
    tmp_path, tiny_shop_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)

    exit_code = main(["slice", "process_order", str(tiny_shop_path), "--depth", "2"])

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "def process_order" in output
    assert "def calculate_total" in output
    assert "def apply_discount" in output
    assert "test_process_order" not in output

    anchors = json.loads((tmp_path / ".devvault" / "anchors.json").read_text())
    assert len(anchors) >= 3
    for anchor in anchors:
        assert set(anchor) == {
            "symbol_id",
            "file",
            "qualname",
            "start_byte",
            "end_byte",
            "base_commit_sha",
            "content_hash",
        }


def test_cli_slice_json_includes_symbols_anchors_and_budget(
    tmp_path, tiny_shop_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)

    exit_code = main(["slice", "process_order", str(tiny_shop_path), "--json"])

    assert exit_code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["target"] == "orders.py::process_order"
    symbol_ids = {symbol["id"] for symbol in data["symbols"]}
    assert symbol_ids == {
        "orders.py::process_order",
        "orders.py::calculate_total",
        "orders.py::apply_discount",
    }
    assert data["used_tokens"] <= data["budget"]
    for symbol in data["symbols"]:
        assert symbol["anchor"]["symbol_id"] == symbol["id"]
        assert symbol["anchor"]["base_commit_sha"]


def test_cli_slice_tests_flag_includes_test_symbols(
    tmp_path, tiny_shop_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)

    exit_code = main(
        ["slice", "process_order", str(tiny_shop_path), "--tests", "--json"]
    )

    assert exit_code == 0
    data = json.loads(capsys.readouterr().out)
    symbol_ids = {symbol["id"] for symbol in data["symbols"]}
    assert "test_orders.py::test_process_order" in symbol_ids


def test_cli_slice_budget_skips_symbols(
    tmp_path, tiny_shop_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)

    exit_code = main(
        ["slice", "process_order", str(tiny_shop_path), "--budget", "80", "--json"]
    )

    assert exit_code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["used_tokens"] <= 80
    assert data["skipped"]


def test_cli_slice_unknown_symbol_returns_error(tiny_shop_path, capsys):
    exit_code = main(["slice", "no_such_symbol", str(tiny_shop_path)])

    assert exit_code == 1
    assert "not found" in capsys.readouterr().err


def test_cli_slice_ambiguous_symbol_lists_candidates(tmp_path, capsys):
    (tmp_path / "a.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def helper():\n    return 2\n", encoding="utf-8")

    exit_code = main(["slice", "helper", str(tmp_path)])

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "ambiguous" in err
    assert "a.py" in err and "b.py" in err
