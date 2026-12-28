from .graph import bfs_distances
from .models import Graph, Symbol


# Author: Le Hai Quy Bui
# Paremeter:
# graph: Graph - the call graph
# name: str - the name of the symbol to find
# Output:
# Symbol | None - the found symbol or None if not found
# Description: find_symbol is a helper function that finds a symbol by name
def find_symbol(graph: Graph, name: str) -> Symbol | None:
    if not name:
        return None
    exact = [s for s in graph.symbols if s.id == name or s.qualname == name]

    if exact:
        return exact[0] if len(exact) == 1 else None
    
    suffix = [s for s in graph.symbols if s.id.endswith(f".{name}")]
    return suffix[0] if len(suffix) == 1 else None
    
# Author: Le Hai Quy Bui
# Paremeter:
# graph: Graph - the call graph
# target_id: str - the id of the target symbol
# depth: int - the depth of the slice
# Output:
# list[Symbol] - the slice of the call graph
# Description: collect_slice is a helper function that collects the slice of the call graph
# call bfs_distances to find the reachable symbols from the target symbol
# then return 0 for target, 1 for direct neighbors, 2 for neighbors of neighbors, etc
# join ids back to Symbol objects
# sort by (distance, symbol.id) 
def collect_slice(graph, target_id, depth=2) -> list[tuple[Symbol, int]]:
    distances = bfs_distances(graph.edges, target_id, max_depth=depth, direction="both")
    by_id = {symbol.id: symbol for symbol in graph.symbols}
    result = []
    for id, d in distances.items():
        if id in by_id:
            result.append((by_id[id], d))
    result.sort(key=lambda x: (x[1], x[0].id))
    return result

