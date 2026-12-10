"""Traces (qt-graphkit D35, slice 3): how one node came to be shown as it is.

A trace runs from where the query started to the node: with a walk in use, the focus node it
came from and each node between, one per ring, each joined by the step that led on
(``CALLS →``); without one, the query as written, then the node. It ends in the node's
**look**: the rules that matched it, its tier, form and port (its ``Why``).

The way back is found in the graph shown: from a node in ring *n*, a neighbour in ring *n - 1*
along step *n*'s relationship, the other way. When none is shown (a step's cap held it
back), the trace says so with a gap.

``trace_graph`` draws a trace as a graph for the backstage window's trace strip (a row, left
to right); ``trace_parts`` names the backstage cards it passed through, for emphasis;
``trace_posts`` gives the guideposts of a stop: walk from here, a step on from here (from the
walk's last ring), exclude this, its type's rule, and the card of the step that admitted it.
No UI toolkit here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from graphkit_core.backstage.graph import ARROWS, Why, rule_label
from graphkit_core.backstage.guide import NEXT_STEPS, Guidepost, _go
from graphkit_core.backstage.tuning import Backstage
from graphkit_core.model import Edge, EdgeType, Graph, Node, NodeType, TypeRegistry

BACK = {"out": "in", "in": "out", "both": "both"}

TRACE_TYPES = TypeRegistry(
    [
        NodeType("Start", "Start", style={"color": "#3d6c9e"}),
        NodeType("Stop", "Stop", style={"color": "#2f7a73"}),
        NodeType("Gap", "Gap", style={"color": "#555555"}),
        NodeType("Look", "Look", style={"color": "#9e6a1e"}),
    ],
    [
        EdgeType("LED_TO", "led to", style={"color": "#8fa3b8"}),
        EdgeType("LOOKS", "looks", style={"color": "#9e6a1e", "label": "never"}),
    ],
)


@dataclass(frozen=True)
class Stop:
    """One stop of a trace: a node shown (``node``), or where the query started (``node``
    "", ``label`` the query), or a gap (``gap``: the way back is not shown)."""

    node: str
    label: str
    type: str = ""
    ring: int | None = None
    via: str = ""  # the step that led here, e.g. "CALLS →"
    gap: bool = False


@dataclass(frozen=True)
class Trace:
    stops: tuple[Stop, ...]
    why: Why | None = None
    walked: bool = False  # a walk in use: the stops are its rings

    @property
    def node(self) -> str:
        return self.stops[-1].node


def trace(
    state: Backstage, graph: Graph, rings: Mapping[str, int], node_id: str, why: Why | None = None
) -> Trace | None:
    """The trace of a node shown in ``graph`` (None: not shown)."""
    node = graph.nodes.get(node_id)
    if node is None:
        return None
    walk = state.walk
    steps = list((walk or {}).get("steps") or [])
    ring = rings.get(node_id)
    if walk is None or ring is None:
        p = state.perspective or {}
        sel = p.get("selection") or {}
        start = f"Query: {sel['query']}" if "query" in sel else "Query (as written)"
        return Trace((Stop("", start), Stop(node_id, node.label, node.type, ring)), why)
    back = [Stop(node_id, node.label, node.type, ring, _via(steps[ring - 1]) if ring else "")]
    here, r = node_id, ring
    while r > 0:
        s = steps[r - 1]
        prev = next(
            (
                n
                for n in graph.neighbors(here, BACK[s.get("direction", "out")], [s["relationship"]])
                if rings.get(n) == r - 1
            ),
            None,
        )
        if prev is None:  # held back by a cap, or not shown: say so
            back.append(Stop("", f"ring {r - 1} (not shown)", ring=r - 1, gap=True))
            break
        p = graph.node(prev)
        r -= 1
        back.append(Stop(prev, p.label, p.type, r, _via(steps[r - 1]) if r else ""))
        here = prev
    return Trace(tuple(reversed(back)), why, walked=True)


def _via(step: Mapping) -> str:
    return f"{step['relationship']} {ARROWS[step.get('direction', 'out')]}"


def trace_parts(trace: Trace) -> list[str]:
    """The backstage cards the trace passed through: the walk's focus and the steps up to the
    node's ring (or the query), the interest stage when it has a tier, the rules that matched
    it, the shape when it stands under a port, the roll-out when it rolled out."""
    out: list[str] = []
    if trace.walked:
        ring = trace.stops[-1].ring or 0
        out += ["walk:focus", *(f"walk:step:{k}" for k in range(ring))]
    else:
        out.append("stage:query")
    why = trace.why
    if why is not None:
        if why.tier:
            out.append("stage:interest")
        out += [f"rule:{k}" for k in why.rules]
        if why.port:
            out.append("stage:shape")
        if why.rolled_out:
            out.append("stage:roll_out")
    return out


def trace_graph(trace: Trace) -> Graph:
    """The trace as a row of cards: ``trace:<k>`` for each stop, joined by the step that led
    on (an always-shown label), then ``trace:look``, the node's look."""
    g = Graph()
    for k, s in enumerate(trace.stops):
        kind = "Gap" if s.gap else "Start" if not s.node else "Stop"
        props: dict = {}
        if s.type:
            props["type"] = s.type
        if s.ring is not None:
            props["ring"] = s.ring
        g.add_node(Node(f"trace:{k}", kind, s.label, props))
        if k:
            said = {"label": s.via} if s.via else {}
            g.add_edge(Edge(f"led:{k}", "LED_TO", f"trace:{k - 1}", f"trace:{k}", said))
    why = trace.why
    if why is not None:
        look: dict = {"rules": ", ".join(f"#{k}" for k in why.rules) or "none matched"}
        for key, value in (
            ("form", why.form),
            ("tier", why.tier),
            ("under port", why.port),
            ("rolled out", why.rolled_out or None),
        ):
            if value is not None:
                look[key] = value
        g.add_node(Node("trace:look", "Look", f"Looks: {why.form or 'as its type'}", look))
        last = f"trace:{len(trace.stops) - 1}"
        g.add_edge(Edge("looks", "LOOKS", last, "trace:look"))
    return g


def trace_posts(state: Backstage, trace: Trace, part: str) -> list[Guidepost]:
    """The guideposts of one card of the trace strip."""
    out: list[Guidepost] = []
    p = state.perspective
    rules = list((p or {}).get("rules") or [])
    if part == "trace:look":
        why = trace.why
        for k in why.rules if why is not None else ():
            if 0 <= k < len(rules):
                out.append(_go(f"rule:{k}", f"Rule #{k}", rule_label(k, rules[k])))
        return out
    try:
        stop = trace.stops[int(part.split(":", 1)[1])]
    except (ValueError, IndexError):
        return out
    if not stop.node:  # where the query started
        if not stop.gap:
            out.append(_go("walk:focus" if trace.walked else "stage:query", "The query card"))
        return out
    walk = state.walk
    schema = state.schema
    known = {x.label for x in schema.labels} if schema is not None else set()
    if trace.walked and stop.ring is not None:
        card = "walk:focus" if stop.ring == 0 else f"walk:step:{stop.ring - 1}"
        name = "Focus card" if stop.ring == 0 else f"Step {stop.ring} card"
        out.append(_go(card, name, "the card that brought it in"))
    focus = {"label": stop.type, "ids": [stop.node]} if stop.type in known else {"ids": [stop.node]}
    out.append(
        Guidepost(
            "trace:walk",
            "Walk from here",
            f"a new walk out from {stop.label}",
            path="walk",
            value={"focus": focus, "steps": []},
        )
    )
    steps = list((walk or {}).get("steps") or [])
    if walk is not None and schema is not None and stop.ring == len(steps):
        for o in schema.steps_from(stop.type)[:NEXT_STEPS]:
            new = {"relationship": o.relationship, "direction": o.direction}
            out.append(
                Guidepost(
                    f"trace:step:{o.relationship}:{o.direction}",
                    f"+ {o.relationship} {ARROWS[o.direction]} ({o.typical})",
                    f"the walk goes on from {stop.type} nodes along {o.relationship}",
                    path="walk.steps",
                    value=[*steps, new],
                )
            )
    if walk is not None and stop.ring:
        skip = list(walk.get("skip") or [])
        out.append(
            Guidepost(
                "trace:exclude",
                "Exclude this",
                f"the walk never brings {stop.label} in, nor goes on through it",
                path="walk.skip",
                value=[*skip, stop.node],
            )
        )
    if p is None:
        out.append(
            Guidepost(
                "trace:rule",
                f"Rule for {stop.type}",
                "rules belong to a perspective: open one first",
                enabled=False,
            )
        )
        return out
    mine = [k for k, r in enumerate(rules) if (r.get("match") or {}).get("type") == stop.type]
    if mine:
        out.append(_go(f"rule:{mine[-1]}", f"Rule #{mine[-1]} for {stop.type}"))
    else:
        out.append(
            Guidepost(
                "trace:rule",
                f"Rule for {stop.type}",
                f"a rule for every {stop.type} node, to tune",
                path="rules",
                value=[*rules, {"match": {"type": stop.type}, "form": "name"}],
            )
        )
    return out
