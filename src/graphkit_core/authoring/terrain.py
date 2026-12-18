"""The terrain a query is authored on: the probed schema (D35), read for authoring (D67).

The schema probe counts what a source holds: each label's nodes and properties, and each step
(from a label, along a relationship, in a direction) with the labels it reaches and its fan-out.
Authoring reads it as **offers**: a step to one target label, with how many edges reach it, or a
property to filter on. Nothing is run against the graph.

Two lists are the source's own data, given with codegraph's as defaults:

- ``umbrella``: labels every node of some other labels also has (codegraph's ``Symbol``); their
  steps repeat the others', so they are left out;
- ``internal``: properties that are identities or the given project, never offered as filters.

A property is a **flag** (true or false, written bare: ``c.def``) when it takes two values, or
one value on only some of the label's nodes.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from graphkit_core.schema import Schema

UMBRELLA = ("Symbol",)
INTERNAL = ("uid", "usr", "id", "key", "project")


@dataclass(frozen=True)
class Prop:
    """A property a label's nodes may have: on how many, with how many distinct values."""

    name: str
    present: int
    distinct: int
    flag: bool = False


@dataclass(frozen=True)
class Step:
    """From ``label`` along ``rel`` in ``direction`` ("out": ``(label)-[rel]->(target)``, "in":
    ``(target)-[rel]->(label)``) to ``target``: ``count`` edges in the whole graph; the fan-out
    per node of ``label`` (median, 95th percentile, most) is the step's, all targets together."""

    label: str
    rel: str
    direction: str
    target: str
    count: int
    median: float = 0
    p95: float = 0
    most: int = 0


class Terrain:
    """A schema read for authoring: labels with counts, steps per target, properties."""

    def __init__(
        self,
        schema: Schema,
        umbrella: Iterable[str] = UMBRELLA,
        internal: Iterable[str] = INTERNAL,
    ) -> None:
        self.schema = schema
        self.umbrella = frozenset(umbrella)
        self.internal = frozenset(internal)
        self.counts = {x.label: x.count for x in schema.labels if x.label not in self.umbrella}
        self.props: dict[str, list[Prop]] = {}
        for x in schema.labels:
            if x.label in self.umbrella:
                continue
            most = max((p.present for p in x.properties), default=0)
            self.props[x.label] = [
                Prop(
                    p.name,
                    p.present,
                    p.distinct,
                    p.distinct == 2 or (p.distinct == 1 and p.present < most),
                )
                for p in x.properties
            ]
        self.steps = [
            Step(
                s.label,
                s.relationship,
                s.direction,
                target,
                n,
                s.fan_out.median,
                s.fan_out.p95,
                s.fan_out.max,
            )
            for s in schema.steps
            if s.label not in self.umbrella and s.fan_out.max > 0
            for target, n in s.targets.items()
            if target not in self.umbrella
        ]

    @property
    def about(self) -> str:
        s = self.schema
        return f"{s.source} / {s.project} at {s.revision}, probed {s.probed_at[:10]}"

    def labels(self) -> list[str]:
        return sorted(self.counts)

    def steps_from(self, label: str) -> list[Step]:
        """Every step from ``label``, busiest first (then by name, so the order is stable)."""
        out = [s for s in self.steps if s.label == label]
        return sorted(out, key=lambda s: (-s.count, s.rel, s.direction, s.target))

    def filters_of(self, label: str) -> list[Prop]:
        """The properties offered as filters: flags first (cheap adjectives), then by how finely
        a property tells nodes apart. Constants and identities are not offered."""
        ps = [
            p
            for p in self.props.get(label, [])
            if p.name not in self.internal and (p.distinct > 1 or p.flag)
        ]
        return sorted(ps, key=lambda p: (not p.flag, -p.distinct / max(p.present, 1), p.name))
