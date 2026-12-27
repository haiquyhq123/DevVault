import pytest

from devvault.graph import bfs_distances, build_adjacency
from devvault.models import Edge


def make_edges():
    return [
        Edge("a", "b", kind="calls", resolved=True),
        Edge("b", "c", kind="calls", resolved=True),
        Edge("c", "a", kind="calls", resolved=True),
        Edge("a", "print", kind="calls", resolved=False),
        Edge("a", "b", kind="calls", resolved=True),
    ]


def test_build_adjacency_ignores_unresolved_and_deduplicates():
    callers, callees = build_adjacency(make_edges())

    assert callers["b"] == {"a"}
    assert callees["a"] == {"b"}
    assert "print" not in callees["a"]


def test_bfs_both_directions_handles_cycles():
    distances = bfs_distances(make_edges(), "a", max_depth=1)

    assert distances == {"a": 0, "b": 1, "c": 1}


def test_bfs_respects_depth_limit():
    edges = [Edge("a", "b"), Edge("b", "c"), Edge("c", "d")]
    distances = bfs_distances(edges, "a", max_depth=1, direction="callees")

    assert distances == {"a": 0, "b": 1}


def test_bfs_only_follows_callers():
    edges = [Edge("a", "b"), Edge("b", "c")]
    distances = bfs_distances(edges, "c", max_depth=2, direction="callers")

    assert distances == {"c": 0, "b": 1, "a": 2}


def test_bfs_missing_start_returns_only_start():
    assert bfs_distances([], "missing") == {"missing": 0}


def test_bfs_rejects_unknown_direction():
    with pytest.raises(ValueError):
        bfs_distances([], "a", direction="sideways")
