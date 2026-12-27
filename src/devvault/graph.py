from collections import defaultdict, deque
from collections.abc import Iterable

from .models import Edge


def build_adjacency(
    edges: Iterable[Edge],
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    callers: dict[str, set[str]] = defaultdict(set)
    callees: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        if edge.kind != "calls" or not edge.resolved:
            continue
        callers[edge.target].add(edge.source)
        callees[edge.source].add(edge.target)
    return dict(callers), dict(callees)


def bfs_distances(
    edges: Iterable[Edge],
    start: str,
    max_depth: int = 2,
    direction: str = "both",
) -> dict[str, int]:
    if direction not in {"callers", "callees", "both"}:
        raise ValueError(f"Unknown direction: {direction!r}")

    callers, callees = build_adjacency(edges)
    distances = {start: 0}
    queue: deque[str] = deque([start])

    while queue:
        current = queue.popleft()
        depth = distances[current]
        if depth >= max_depth:
            continue

        neighbors: set[str] = set()
        if direction in {"callers", "both"}:
            neighbors.update(callers.get(current, set()))
        if direction in {"callees", "both"}:
            neighbors.update(callees.get(current, set()))

        for neighbor in sorted(neighbors):
            if neighbor not in distances:
                distances[neighbor] = depth + 1
                queue.append(neighbor)

    return distances
