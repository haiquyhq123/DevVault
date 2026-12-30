from dataclasses import dataclass
from typing import Any


# this class represents a class, function, or method in the codebase
@dataclass(frozen=True)
class Symbol:
    id: str
    name: str
    qualname: str
    kind: str
    file: str
    start_byte: int
    end_byte: int
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "qualname": self.qualname,
            "kind": self.kind,
            "file": self.file,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
            "content_hash": self.content_hash,
        }

# this class represents a directed relationship from one symbol to another
@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    kind: str = "calls"
    resolved: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "from": self.source,
            "to": self.target,
            "kind": self.kind,
            "resolved": self.resolved,
        }

# this class represents a snapshot/bookmark of where a symbol came from
# (file, byte range, git commit, and content hash) so it can be traced or verified later
@dataclass(frozen=True)
class Anchor:
    symbol_id: str
    file: str
    qualname: str
    start_byte: int
    end_byte: int
    base_commit_sha: str
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol_id": self.symbol_id,
            "file": self.file,
            "qualname": self.qualname,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
            "base_commit_sha": self.base_commit_sha,
            "content_hash": self.content_hash,
        }

# mutable containner holding nodes and edges
@dataclass
class Graph:
    symbols: list[Symbol]
    edges: list[Edge]

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbols": [symbol.to_dict() for symbol in self.symbols],
            "edges": [edge.to_dict() for edge in self.edges],
        }
