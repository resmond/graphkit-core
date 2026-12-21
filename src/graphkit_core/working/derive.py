"""Derivation: relationships worked out from the facts in a working graph, not stored anywhere.

A derived edge names its rule and the edges it rests on (``Edge.rule``, ``Edge.rests_on``), so
"why is this here?" has an answer, and ``Graph.discard_derived`` throws it away without touching
a fact.

**Would notice** (``WOULD_NOTICE``): a test would notice a change in a function when the test
creates an object of a type, the type runs a function when it is recomputed, and that function
reaches the changed one by calls through functions with few callers (at most ``few``; a general
helper is not followed). Two strengths:

- ``about``: the test's file is named after the type (``TestPad.py`` or ``Pad.cpp`` for
  ``...::Pad``): the test is about it.
- ``uses``: it only creates one.

When several routes lead from one test to one function, the strongest is kept, then the shortest.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePath

from graphkit_core.model import Edge, Graph

WOULD_NOTICE = "would-notice"
ABOUT, USES = "about", "uses"
STRENGTHS = (ABOUT, USES)  # strongest first


@dataclass(frozen=True)
class Edges:
    """The relationship types the rule reads, as the source names them."""

    creates: str = "CREATES"  # test -> type
    runs: str = "RUNS"  # type -> the function its recompute runs
    calls: str = "CALLS"  # function -> function
    callers: str = "callers"  # the node property: how many callers a function has


def short_name(type_name: str) -> str:
    """``PartDesign::Pad`` -> ``Pad``; ``a.b.Pad`` -> ``Pad``."""
    return re.split(r"::|\.", type_name)[-1]


def is_about(file: str, type_name: str) -> bool:
    """Whether a file is named after the type: ``TestPad.py``, ``Pad.cpp``, ``test_pad.py``,
    ``PadTest.cpp``; not ``TestPadding.py``."""
    stem = PurePath(file).stem.lower().replace("_", "")
    name = short_name(type_name).lower()
    return bool(name) and stem in (name, f"test{name}", f"{name}test", f"{name}tests")


def followed(graph: Graph, node_id: str, few: int, edges: Edges = Edges()) -> bool:
    """Whether a function has few enough callers to be followed (a general helper is not)."""
    callers = graph.node(node_id).properties.get(edges.callers)
    return isinstance(callers, int) and callers <= few


def reach(graph: Graph, start: str, few: int, edges: Edges = Edges()) -> dict[str, tuple[str, ...]]:
    """The functions ``start`` reaches over calls through followed functions, each with the
    ids of the call edges on the way (``start`` itself with none), nearest first."""
    out: dict[str, tuple[str, ...]] = {start: ()}
    frontier = [start]
    while frontier:
        nxt = []
        for f in frontier:
            for e in graph.edges_of(f, "out", [edges.calls]):
                if e.target not in out and followed(graph, e.target, few, edges):
                    out[e.target] = (*out[f], e.id)
                    nxt.append(e.target)
        frontier = nxt
    return out


def would_notice(graph: Graph, few: int, edges: Edges = Edges()) -> list[Edge]:
    """Derive *would notice* edges (test -> function) into ``graph``; returns them."""
    reached: dict[str, dict[str, tuple[str, ...]]] = {}
    best: dict[tuple[str, str], tuple[int, int, str, tuple[str, ...]]] = {}
    for creates in [e for e in graph.edges.values() if e.type == edges.creates]:
        test, type_id = creates.source, creates.target
        file = str(graph.node(test).properties.get("file", ""))
        strength = ABOUT if is_about(file, type_id) else USES
        for runs in graph.edges_of(type_id, "out", [edges.runs]):
            if runs.target not in reached:
                reached[runs.target] = reach(graph, runs.target, few, edges)
            for function, route in reached[runs.target].items():
                rests = (creates.id, runs.id, *route)
                rank = (STRENGTHS.index(strength), len(rests), type_id, rests)
                key = (test, function)
                if key not in best or rank < best[key]:
                    best[key] = rank
    made = []
    with graph.batch():
        for (test, function), (k, _, via, rests) in sorted(best.items()):
            edge = Edge(
                f"{WOULD_NOTICE}:{test}>{function}",
                WOULD_NOTICE,
                test,
                function,
                {"strength": STRENGTHS[k], "via": via},
                rule=WOULD_NOTICE,
                rests_on=rests,
            )
            graph.add_edge(edge)
            made.append(edge)
    return made
