from .models import Graph, Symbol


# Author: Le Hai Quy Bui
# Parameter:
# graph: Graph - the call graph that holds the call edges
# symbols: list[Symbol] - the symbols that will become notebook cells
# Output:
# list[Symbol] - the same symbols ordered so dependencies come first
# Description: dependency_order sorts the slice so every function appears after
# the functions it calls. This lets notebook cells run from top to bottom.
# Only resolved "calls" edges between the given symbols are used, so edges that
# point outside the slice or come from other edge kinds do not change the order.
# Cycles are allowed: a symbol that is already being visited is skipped, so the
# walk always finishes. Sorting ids and dependencies keeps the order stable.
def dependency_order(graph: Graph, symbols: list[Symbol]) -> list[Symbol]:
    by_id = {symbol.id: symbol for symbol in symbols}
    deps: dict[str, set[str]] = {symbol.id: set() for symbol in symbols}

    for edge in graph.edges:
        if (
            edge.kind == "calls"
            and edge.resolved
            and edge.source in by_id
            and edge.target in by_id
        ):
            deps[edge.source].add(edge.target)

    ordered: list[Symbol] = []
    # state: missing = not visited yet, 1 = still visiting, 2 = finished
    state: dict[str, int] = {}

    def visit(symbol_id: str) -> None:
        if state.get(symbol_id) in (1, 2):
            return
        state[symbol_id] = 1
        for dep in sorted(deps[symbol_id]):
            visit(dep)
        state[symbol_id] = 2
        ordered.append(by_id[symbol_id])

    for symbol_id in sorted(by_id):
        visit(symbol_id)

    return ordered
