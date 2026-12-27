from devvault.models import Anchor, Edge, Graph, Symbol


def make_symbol():
    return Symbol(
        id="orders.py::process_order",
        name="process_order",
        qualname="process_order",
        kind="function",
        file="orders.py",
        start_byte=10,
        end_byte=40,
        content_hash="sha256:abc",
    )


def test_symbol_to_dict():
    assert make_symbol().to_dict() == {
        "id": "orders.py::process_order",
        "name": "process_order",
        "qualname": "process_order",
        "kind": "function",
        "file": "orders.py",
        "start_byte": 10,
        "end_byte": 40,
        "content_hash": "sha256:abc",
    }


def test_edge_to_dict():
    edge = Edge("a", "b", kind="calls", resolved=False)

    assert edge.to_dict() == {
        "from": "a",
        "to": "b",
        "kind": "calls",
        "resolved": False,
    }


def test_anchor_to_dict():
    anchor = Anchor(
        symbol_id="orders.py::process_order",
        file="examples/tiny_shop/orders.py",
        qualname="process_order",
        start_byte=10,
        end_byte=40,
        base_commit_sha="abc123",
        content_hash="sha256:abc",
    )

    assert anchor.to_dict() == {
        "symbol_id": "orders.py::process_order",
        "file": "examples/tiny_shop/orders.py",
        "qualname": "process_order",
        "start_byte": 10,
        "end_byte": 40,
        "base_commit_sha": "abc123",
        "content_hash": "sha256:abc",
    }


def test_graph_to_dict_serializes_symbols_and_edges():
    graph = Graph(symbols=[make_symbol()], edges=[Edge("a", "b")])

    assert graph.to_dict() == {
        "symbols": [make_symbol().to_dict()],
        "edges": [Edge("a", "b").to_dict()],
    }
