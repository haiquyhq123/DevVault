from pathlib import Path
from .models import Graph, Symbol
from .graph import bfs_distances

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