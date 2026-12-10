"""The schema graph (qt-graphkit D35): what a source holds, counted; the map for queries.

A ``Schema`` lists the source's labels (with how many nodes each has, and their properties)
and its steps: from a label, along a relationship type, in a direction, to the labels reached,
with the step's fan-out. ``to_graph`` draws it as a graph: a node per label, an edge per
relationship type between the labels it joins, each with its counts and cardinality class.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.schema.classes import FanOut, property_kind

DIRECTIONS = ("out", "in")
FORMAT = 1  # the cache's layout; a cache of another layout is probed again


@dataclass(frozen=True)
class PropertyStats:
    """A property of a label: how many nodes have it, and how many distinct values it takes
    (``sampled``: counted over a sample of the label's nodes)."""

    name: str
    present: int
    distinct: int
    sampled: bool = False

    @property
    def kind(self) -> str:
        return property_kind(self.present, self.distinct)


@dataclass(frozen=True)
class LabelStats:
    label: str
    count: int
    properties: tuple[PropertyStats, ...] = ()

    def prop(self, name: str) -> PropertyStats | None:
        return next((p for p in self.properties if p.name == name), None)


@dataclass(frozen=True)
class StepStats:
    """From nodes of ``label`` along ``relationship``, ``direction`` "out" or "in": the labels
    reached (with how many edges reach each) and the fan-out per node of ``label``."""

    label: str
    relationship: str
    direction: str
    fan_out: FanOut
    targets: Mapping[str, int] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.label, self.relationship, self.direction)

    @property
    def typical(self) -> str:
        return self.fan_out.typical

    @property
    def worst(self) -> str:
        return self.fan_out.worst


@dataclass(frozen=True)
class Schema:
    """What a source holds, counted. ``source``, ``project`` and ``revision`` say what was
    probed; ``probed_at`` when (ISO time)."""

    source: str
    labels: tuple[LabelStats, ...] = ()
    steps: tuple[StepStats, ...] = ()
    project: str = ""
    revision: str = ""
    probed_at: str = ""

    def label(self, name: str) -> LabelStats | None:
        return next((x for x in self.labels if x.label == name), None)

    def steps_from(self, label: str, direction: str | None = None) -> list[StepStats]:
        """The steps a walk could take from nodes of ``label`` (all directions by default),
        busiest first; a step that never leads anywhere is left out."""
        out = [
            s
            for s in self.steps
            if s.label == label
            and direction in (None, s.direction)
            and s.fan_out.max > 0  # class "none": never leads anywhere
        ]
        return sorted(out, key=lambda s: (-s.fan_out.edges, s.relationship, s.direction))

    def step(self, label: str, relationship: str, direction: str) -> StepStats | None:
        return next((s for s in self.steps if s.key == (label, relationship, direction)), None)

    # ---- as a graph --------------------------------------------------------------------
    def to_graph(self) -> Graph:
        """A node per label (``label:<name>``) and an edge per relationship type between the
        labels it joins (direction "out" only: each edge once), with counts and classes."""
        g = Graph()
        with g.batch():
            for x in self.labels:
                props: dict[str, Any] = {"count": x.count}
                for p in x.properties:
                    props[f"{p.name}"] = f"{p.kind}, {p.distinct} values"
                g.add_node(Node(f"label:{x.label}", "Label", x.label, props))
            for s in self.steps:
                if s.direction != "out":
                    continue
                back = self.step_back(s)
                for target, n in sorted(s.targets.items()):
                    if f"label:{target}" not in g:
                        continue
                    g.add_edge(
                        Edge(
                            f"step:{s.label}:{s.relationship}:{target}",
                            s.relationship,
                            f"label:{s.label}",
                            f"label:{target}",
                            {
                                "edges": n,
                                "out": s.typical,
                                "out at most": s.worst,
                                "in": back.typical if back else "",
                                "in at most": back.worst if back else "",
                            },
                        )
                    )
        return g

    def step_back(self, s: StepStats) -> StepStats | None:
        """The same relationship seen from its other end, for a single target label."""
        if len(s.targets) != 1:
            return None
        (target,) = s.targets
        return self.step(target, s.relationship, "in" if s.direction == "out" else "out")

    # ---- saved form --------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "source": self.source,
            "project": self.project,
            "revision": self.revision,
            "probed_at": self.probed_at,
            "labels": [
                {
                    "label": x.label,
                    "count": x.count,
                    "properties": [
                        {
                            "name": p.name,
                            "present": p.present,
                            "distinct": p.distinct,
                            "sampled": p.sampled,
                        }
                        for p in x.properties
                    ],
                }
                for x in self.labels
            ],
            "steps": [
                {
                    "label": s.label,
                    "relationship": s.relationship,
                    "direction": s.direction,
                    "fan_out": s.fan_out.to_dict(),
                    "targets": dict(s.targets),
                }
                for s in self.steps
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Schema:
        if data.get("format") != FORMAT:
            raise ValueError(f"schema cache format {data.get('format')!r}, not {FORMAT}")
        return cls(
            source=str(data.get("source", "")),
            project=str(data.get("project", "")),
            revision=str(data.get("revision", "")),
            probed_at=str(data.get("probed_at", "")),
            labels=tuple(
                LabelStats(
                    x["label"],
                    int(x["count"]),
                    tuple(
                        PropertyStats(
                            p["name"], int(p["present"]), int(p["distinct"]), bool(p["sampled"])
                        )
                        for p in x.get("properties", [])
                    ),
                )
                for x in data.get("labels", [])
            ),
            steps=tuple(
                StepStats(
                    s["label"],
                    s["relationship"],
                    s["direction"],
                    FanOut(**{k: int(v) for k, v in s["fan_out"].items()}),
                    {k: int(v) for k, v in s.get("targets", {}).items()},
                )
                for s in data.get("steps", [])
            ),
        )
