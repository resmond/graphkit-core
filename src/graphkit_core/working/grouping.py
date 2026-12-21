"""Groupings: which members of a working graph belong together, worked out from its links (a
derivation; needs the ``[analysis]`` extra, networkx).

Members are grouped by **unit** (a file with its header: the members' ``unit`` property), as
codegraph's ``cg-structure`` does, so a grouping by links with its settings reproduces the
server's clusters. A rule is data: which kinds of edge count and how much, how a link's uses are
read, whether a link to something many use counts less, and Louvain's seed and resolution.

A grouping becomes derived parts of the graph: a computed node per group of ``min_size`` units
or more, and a ``MEMBER_OF`` edge from each member that names the rule and rests on the edges
that tie it to the rest of its group. ``Graph.discard_derived(rule)`` takes it away again.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import combinations
from statistics import mean
from typing import Any

from graphkit_core.model import Edge, Graph, Node

MEMBER_OF = "MEMBER_OF"
GROUP = "Group"


@dataclass(frozen=True)
class GroupingRule:
    name: str
    kinds: Mapping[str, float]  # edge type -> how much one link of it counts
    uses: str = ""  # the edge property listing each link's uses (log2(1 + n) each); "": 1 each
    count: str = ""  # the edge property counting the links (log2(1 + count)); "": 1
    damp_common: bool = False  # a link counts less the more units use its target
    seed: int = 1
    resolution: float = 1.0
    min_size: int = 3  # units; a smaller group gets no name
    unit: str = "unit"  # the members' property that joins files into units

    def settings(self) -> dict[str, Any]:
        return {
            "kinds": dict(self.kinds),
            "uses": self.uses,
            "count": self.count,
            "damp_common": self.damp_common,
            "seed": self.seed,
            "resolution": self.resolution,
            "min_size": self.min_size,
            "unit": self.unit,
        }


# cg-structure's (codegraph packages/structure rules.py, WEIGHTS and Structure.clusters)
BY_LINKS = GroupingRule(
    "by-links",
    {
        "INHERITS": 3.0,
        "CALLS": 1.0,
        "REFERENCES": 1.0,
        "READS": 0.5,
        "WRITES": 0.5,
        "USES_TYPE": 0.5,
    },  # fmt: skip
    uses="ns",
    damp_common=True,
)
# files changed in the same commits: a different kind of evidence from the links
BY_CHANGE = GroupingRule("by-change", {"CO_CHANGED": 1.0}, count="commits")


@dataclass(frozen=True)
class Grouping:
    rule: GroupingRule
    units: tuple[str, ...]  # every unit grouped, in order
    groups: tuple[frozenset[str], ...]  # all of Louvain's groups, largest first
    stability: float | None = None  # share of pairs another seed keeps (None: not measured)
    top: Mapping[int, tuple[str, ...]] = field(default_factory=dict)  # group -> most linked

    @property
    def named(self) -> tuple[frozenset[str], ...]:
        """The groups of ``min_size`` units or more."""
        return tuple(g for g in self.groups if len(g) >= self.rule.min_size)

    def group_of(self) -> dict[str, int]:
        """unit -> its named group's index (units in no named group are left out)."""
        return {u: i for i, g in enumerate(self.named) for u in g}


def units_of(graph: Graph, members: Iterable[Node], unit: str = "unit") -> dict[str, list[str]]:
    """unit -> its members' ids, for members that have a unit."""
    out: dict[str, list[str]] = defaultdict(list)
    for n in members:
        u = n.properties.get(unit)
        if u:
            out[str(u)].append(n.id)
    return dict(sorted(out.items()))


def _weights(graph: Graph, unit_of: Mapping[str, str], rule: GroupingRule) -> dict:
    weight: dict[tuple[str, str], float] = defaultdict(float)
    for e in graph.edges.values():
        w = rule.kinds.get(e.type)
        if w is None or e.derived:
            continue
        a, b = unit_of.get(e.source), unit_of.get(e.target)
        if not a or not b or a == b:
            continue
        if rule.uses:
            ns = e.properties.get(rule.uses) or [1]
            weight[a, b] += sum(w * math.log2(1 + (n or 1)) for n in ns)
        elif rule.count:
            weight[a, b] += w * math.log2(1 + (e.properties.get(rule.count) or 1))
        else:
            weight[a, b] += w
    return weight


def _louvain(units: list[str], weight: Mapping, rule: GroupingRule, seed: int) -> list[set[str]]:
    import networkx as nx

    users: dict[str, int] = defaultdict(int)
    for _, b in weight:
        users[b] += 1
    u = nx.Graph()
    u.add_nodes_from(units)
    for (a, b), w in sorted(weight.items()):
        x = math.log2(1 + w)
        if rule.damp_common:
            x /= math.log2(1 + users[b] + 1)
        u.add_edge(a, b, weight=x + (u[a][b]["weight"] if u.has_edge(a, b) else 0))
    found = nx.community.louvain_communities(u, seed=seed, resolution=rule.resolution)
    return sorted(found, key=lambda c: (-len(c), min(c)))


def _pairs(groups: Iterable[Iterable[str]]) -> set[tuple[str, str]]:
    return {p for g in groups for p in combinations(sorted(g), 2)}


def group(graph: Graph, members: Iterable[Node], rule: GroupingRule, seeds: int = 8) -> Grouping:
    """Group the members' units by ``rule``; with ``seeds`` > 1 also how stable it is: of the
    pairs one seed puts together, the share another keeps (as ``cg-structure`` measures it)."""
    by_unit = units_of(graph, members, rule.unit)
    unit_of = {m: u for u, ms in by_unit.items() for m in ms}
    units = sorted(by_unit)
    weight = _weights(graph, unit_of, rule)
    groups = _louvain(units, weight, rule, rule.seed)
    stability = None
    if seeds > 1:
        runs = [_pairs(_louvain(units, weight, rule, s)) for s in range(seeds)]
        stability = mean(
            len(a & b) / len(a | b) if a | b else 1.0 for a, b in combinations(runs, 2)
        )
    linked: dict[str, int] = defaultdict(int)  # how many units link to each (its users)
    for _, b in weight:
        linked[b] += 1
    top = {
        i: tuple(sorted(g, key=lambda x: (-linked[x], x))[:5])
        for i, g in enumerate(groups)
        if len(g) >= rule.min_size
    }
    return Grouping(rule, tuple(units), tuple(frozenset(g) for g in groups), stability, top)


def derive_groups(graph: Graph, members: Iterable[Node], grouping: Grouping) -> list[Edge]:
    """Put a grouping into the graph: a computed node per named group, and a derived
    ``MEMBER_OF`` edge from each member, resting on its edges to the rest of its group."""
    rule = grouping.rule
    by_unit = units_of(graph, members, rule.unit)
    member_ids = {m for ms in by_unit.values() for m in ms}
    made: list[Edge] = []
    with graph.batch():
        graph.discard_derived(rule.name)
        for i, g in enumerate(grouping.named):
            gid = f"group:{rule.name}:{i + 1}"
            label = ", ".join(t.rsplit("/", 1)[-1] for t in grouping.top.get(i, ())[:3])
            graph.add_node(
                Node(
                    gid,
                    GROUP,
                    f"{rule.name} {i + 1}: {label}",
                    {"rule": rule.name, "size": len(g), "top": list(grouping.top.get(i, ()))},
                    computed=True,
                )
            )
            mates = {m for u in g for m in by_unit[u]}
            for u in sorted(g):
                for m in by_unit[u]:
                    ties = sorted(
                        e.id
                        for e in graph.edges_of(m, "both", rule.kinds)
                        if not e.derived
                        and (e.target if e.source == m else e.source) in mates - set(by_unit[u])
                        and (e.target if e.source == m else e.source) in member_ids
                    )
                    edge = Edge(
                        f"{rule.name}:{m}>{gid}",
                        MEMBER_OF,
                        m,
                        gid,
                        {"unit": u},
                        rule=rule.name,
                        rests_on=tuple(ties),
                    )
                    graph.add_edge(edge)
                    made.append(edge)
    return made


def pair_share(a: Iterable[Iterable[str]], b: Iterable[Iterable[str]], among: set[str]) -> float:
    """Of the pairs of ``among`` that ``a`` puts together, the share ``b`` does too."""
    pa = {p for p in _pairs(a) if p[0] in among and p[1] in among}
    pb = _pairs(b)
    return len(pa & pb) / len(pa) if pa else 1.0
