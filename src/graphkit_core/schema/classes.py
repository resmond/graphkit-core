"""Cardinality classes (qt-graphkit D35): a step's fan-out, classed by how it can be shown.

A step's **fan-out** is how many edges of one relationship type, in one direction, each node of
a label has. Its class says what the step can bear:

    none      always 0                     not offered as a step
    one       exactly 1                    shown on the node itself (a property or a port)
    optional  0 or 1                       like one, drawn as optional
    few       up to FEW_MAX                expanded as nodes
    many      up to MANY_MAX               an aggregate node with a count, opened in pages
    huge      over MANY_MAX                never expanded: a summary and a sample

The boundaries are a start, left open for discussion over time (D35): they are named here so
they can be changed, and later tuned.

Properties are classed too, by how many distinct values they take: a property with few values
can drive a colour, a band or a port category; one with a value per node is an identifier.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

FEW_MAX = 10  # open for discussion (D35)
MANY_MAX = 1000  # open for discussion (D35)
CATEGORICAL_MAX = 12  # distinct values a property may take and still be a category

CLASSES = ("none", "one", "optional", "few", "many", "huge")
PROPERTY_KINDS = ("constant", "categorical", "identifier", "varied")


def classify(lo: int, hi: int) -> str:
    """The class of a fan-out from its least ``lo`` to its greatest ``hi``."""
    if hi <= 0:
        return "none"
    if hi == 1:
        return "one" if lo >= 1 else "optional"
    if hi <= FEW_MAX:
        return "few"
    if hi <= MANY_MAX:
        return "many"
    return "huge"


def _quantile(ordered: Sequence[int], q: float) -> int:
    """The value at quantile ``q`` of an ordered list (nearest rank, as Cypher's
    percentileDisc)."""
    if not ordered:
        return 0
    i = max(0, min(len(ordered) - 1, round(q * len(ordered) + 0.5) - 1))
    return ordered[i]


@dataclass(frozen=True)
class FanOut:
    """How many edges a step gives each node: over ``nodes`` nodes, ``edges`` in all."""

    nodes: int = 0
    edges: int = 0
    min: int = 0
    median: int = 0
    p95: int = 0
    max: int = 0

    @classmethod
    def of(cls, counts: Sequence[int]) -> FanOut:
        """From each node's count (a node with none counts 0)."""
        ordered = sorted(counts)
        if not ordered:
            return cls()
        return cls(
            nodes=len(ordered),
            edges=sum(ordered),
            min=ordered[0],
            median=_quantile(ordered, 0.5),
            p95=_quantile(ordered, 0.95),
            max=ordered[-1],
        )

    @property
    def typical(self) -> str:
        """The class most nodes are in: from the least to the 95th percentile. A step that
        only some nodes take (most have none) is optional, never none: none means always 0."""
        if self.p95 == 0 and self.max > 0:
            return "optional"
        return classify(self.min, self.p95)

    @property
    def worst(self) -> str:
        """The class of the node with the most: what expanding the busiest one would bring."""
        return classify(self.min, self.max)

    def to_dict(self) -> dict[str, int]:
        return {
            "nodes": self.nodes,
            "edges": self.edges,
            "min": self.min,
            "median": self.median,
            "p95": self.p95,
            "max": self.max,
        }


def property_kind(present: int, distinct: int) -> str:
    """How a property can be used, from the nodes that have it and its distinct values."""
    if distinct <= 1:
        return "constant"
    if distinct <= CATEGORICAL_MAX:  # a handful of nodes each with its own value: still few
        return "categorical"
    if distinct == present:
        return "identifier"
    return "varied"
