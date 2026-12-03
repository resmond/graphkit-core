"""Node and edge types: what kinds of things a source has, and how to show them.

Display hints are plain data (colours, shape names); the view decides what they mean, so the
model stays free of Qt. A source describes its types once (``GraphSource.describe``); the view
styles nodes from the registry.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Any

UNKNOWN = "unknown"


class PortDirection(StrEnum):
    IN = "in"
    OUT = "out"


@dataclass(frozen=True)
class PortSpec:
    """A named connection point a node type offers (NodeGraphQt draws edges between ports)."""

    name: str
    direction: PortDirection
    multi: bool = True  # may take several edges


DEFAULT_PORTS = (PortSpec("in", PortDirection.IN), PortSpec("out", PortDirection.OUT))


def _frozen(m: Mapping[str, Any] | None) -> Mapping[str, Any]:
    return MappingProxyType(dict(m or {}))


@dataclass(frozen=True)
class NodeType:
    name: str
    title: str = ""  # human-readable; defaults to name
    ports: tuple[PortSpec, ...] = DEFAULT_PORTS
    style: Mapping[str, Any] = field(default_factory=dict)  # e.g. {"color": "#4a7"}

    def __post_init__(self) -> None:
        object.__setattr__(self, "style", _frozen(self.style))
        if not self.title:
            object.__setattr__(self, "title", self.name)
        names = [p.name for p in self.ports]
        if len(names) != len(set(names)):
            raise ValueError(f"node type {self.name!r}: duplicate port names {names}")

    def port(self, name: str) -> PortSpec:
        for p in self.ports:
            if p.name == name:
                return p
        raise KeyError(f"node type {self.name!r} has no port {name!r}")


@dataclass(frozen=True)
class EdgeType:
    name: str
    title: str = ""
    directed: bool = True
    style: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "style", _frozen(self.style))
        if not self.title:
            object.__setattr__(self, "title", self.name)


class TypeRegistry:
    """Node and edge types by name. Unknown names resolve to a generic type, never an error,
    so data from a source that grew a new label still shows."""

    def __init__(
        self, node_types: Iterable[NodeType] = (), edge_types: Iterable[EdgeType] = ()
    ) -> None:
        self._nodes: dict[str, NodeType] = {}
        self._edges: dict[str, EdgeType] = {}
        for t in node_types:
            self.add_node_type(t)
        for t in edge_types:
            self.add_edge_type(t)

    def add_node_type(self, t: NodeType) -> None:
        if t.name in self._nodes:
            raise ValueError(f"node type {t.name!r} already registered")
        self._nodes[t.name] = t

    def add_edge_type(self, t: EdgeType) -> None:
        if t.name in self._edges:
            raise ValueError(f"edge type {t.name!r} already registered")
        self._edges[t.name] = t

    def node_type(self, name: str) -> NodeType:
        return self._nodes.get(name) or NodeType(name or UNKNOWN)

    def edge_type(self, name: str) -> EdgeType:
        return self._edges.get(name) or EdgeType(name or UNKNOWN)

    def has_node_type(self, name: str) -> bool:
        return name in self._nodes

    @property
    def node_types(self) -> tuple[NodeType, ...]:
        return tuple(self._nodes.values())

    @property
    def edge_types(self) -> tuple[EdgeType, ...]:
        return tuple(self._edges.values())
