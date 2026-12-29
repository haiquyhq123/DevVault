from collections import defaultdict, deque
from collections.abc import Iterable

from .models import Edge


# Author: Le Hai Quy Bui
# Paremeter:
# edges: Iterable[Edge] - an iterable of edges
# Output:
# tuple[dict[str, set[str]], dict[str, set[str]]] - a tuple of callers and callees
# Description: build_adjacency is a helper function that builds an adjacency list from a list of edges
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

# Author: Le Hai Quy Bui
# Paremeter:
# edges: Iterable[Edge] - an iterable of edges
# start: str - the starting symbol
# max_depth: int - the maximum depth to search
# direction: str - the direction to search
# Output:
# dict[str, int] - a dictionary of distances from the start symbol
# Description: bfs_distances is a helper function that performs a breadth-first search to find distances from a starting symbol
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
