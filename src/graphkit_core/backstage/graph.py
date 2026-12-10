"""The backstage graph: the presentation chain of the view as nodes, in the order it acts (D32).

    Query ─THEN→ Interest ─THEN→ Rules ─THEN→ Shape ─THEN→ Camera ─THEN→ Roll-out ─THEN→ Steps
                                 ┌ rule #0 ┐   └──────────── Staging ─────────────┘
                                 │   │NEXT │
                                 │ rule #1 │   (the rules inside the Rules card's box,
                                 │   │NEXT │    each later one overriding the earlier)
                                 └ rule #2 ┘
    Why: <node> ─MATCHED→ the stages that placed it; the rules that matched it are emphasised
    Edge: <from> <TYPE> <to>, an edge selected in the main view (D37), for its guideposts

The first rule has only a ``next`` port; each later one has ``previous`` and ``next``. A rule
is in the Rules box because it is a rule: no edge says so. ``layout.backstage_layout`` places
the chain, the boxes and their members.

With a walk in use (D35), its focus and steps take the query's place, each a card, and the
results are shown in the plain view:

    Focus ─THEN→ Step 1 ─THEN→ Step 2 ─THEN→ Shape ─THEN→ Roll-out ─THEN→ Steps

Each stage is a node whose properties are the values in effect (shown as a card); ``fields``
(in ``tuning``) says which of them can be tuned. With ``why`` given (a node selected in the
main view), a Why node says how that node got its look and links the rules that matched it.
Node ids are stable (``stage:<name>``, ``rule:<k>``, ``why``, ``edge``) so a window can keep
its layout across changes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from graphkit_core.backstage.tuning import Backstage, fan_out_text, step_stats
from graphkit_core.model import (
    Edge,
    EdgeType,
    Graph,
    Node,
    NodeType,
    PortDirection,
    PortSpec,
    TypeRegistry,
)

PREVIOUS = PortSpec("previous", PortDirection.IN, multi=False)
NEXT = PortSpec("next", PortDirection.OUT)
RULE_STYLE = {"color": "#5a6f3a", "port_sides": "top-bottom"}

TYPES = TypeRegistry(
    [
        NodeType("Stage", "Stage", style={"color": "#3d6c9e"}),
        # a column: previous on top, next at the bottom, whatever the view's direction (D37)
        NodeType("FirstRule", "Rule", ports=(NEXT,), style=RULE_STYLE),
        NodeType("Rule", "Rule", ports=(PREVIOUS, NEXT), style=RULE_STYLE),
        NodeType("Why", "Why", style={"color": "#9e6a1e"}),
        NodeType("Edge", "Edge", ports=(), style={"color": "#9e6a1e"}),
        NodeType("Walk", "Walk", style={"color": "#2f7a74"}),
    ],
    [
        EdgeType("THEN", "then", style={"color": "#7a8ea8", "label": "never"}),
        EdgeType("NEXT", "next", style={"color": "#8fa36a", "label": "never"}),
        EdgeType("MATCHED", "matched", style={"color": "#ffb000"}),
    ],
)
VALUE = 40  # characters of a value on a card


@dataclass(frozen=True)
class Why:
    """How one node of the main view got its look (from its ``NodeLook``)."""

    node: str
    label: str
    rules: tuple[int, ...] = ()
    tier: str | None = None
    distance: int | None = None
    port: str | None = None
    form: str | None = None
    rolled_out: bool = False


@dataclass(frozen=True)
class EdgeWhy:
    """An edge selected in the main view (one pipe: one or more edges of one type between the
    same two nodes), for its card and guideposts (D37)."""

    type: str
    source: str
    target: str
    source_label: str = ""
    target_label: str = ""
    source_type: str = ""
    target_type: str = ""
    count: int = 1


def _short(v: Any) -> Any:
    if isinstance(v, Mapping):
        v = ", ".join(f"{k}={_short(x)}" for k, x in v.items())
    elif isinstance(v, list | tuple):
        v = ", ".join(str(_short(x)) for x in v)
    if isinstance(v, str) and len(v) > VALUE:
        return v[: VALUE - 1] + "…"
    return v


def _flat(data: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, Mapping) and all(not isinstance(x, Mapping) for x in v.values()):
            if len(v) <= 3 and all(isinstance(x, int | float) for x in v.values()):
                out[f"{prefix}{k}"] = _short(v)  # spacing = x=190, y=62
                continue
        if isinstance(v, Mapping):
            out |= _flat(v, f"{prefix}{k}.")
        else:
            out[f"{prefix}{k}"] = _short(v)
    return out


def rule_label(k: int, rule: Mapping[str, Any]) -> str:
    """``#2 type=Component → form, color``: the match and what it sets."""
    match = rule.get("match") or {}
    what = ", ".join(f"{m}={_short(v)}" for m, v in match.items()) or "every node"
    sets = ", ".join(c for c in rule if c != "match")
    return f"#{k} {what} → {sets}"


ARROWS = {"out": "→", "in": "←", "both": "↔"}


def backstage_graph(
    state: Backstage,
    why: Why | None = None,
    shown: int | None = None,
    rings: Sequence[int] | None = None,
    edge: EdgeWhy | None = None,
) -> Graph:
    """The presentation chain of ``state`` as a graph (see the module's doc). ``rings``: how
    many nodes each ring of the walk's result holds; ``edge``: an edge selected in the main
    view, shown as an Edge card whose guideposts act on it (D37)."""
    g = Graph()
    p = state.perspective
    settings = state.settings.to_dict()
    chain: list[str] = []

    def stage(name: str, label: str, props: Mapping[str, Any]) -> None:
        g.add_node(Node(f"stage:{name}", "Stage", label, dict(props)))
        chain.append(f"stage:{name}")

    if state.walk is not None:
        chain += _walk_cards(g, state, rings)
    elif p is None:
        stage("query", "No perspective", {"shown": shown} if shown is not None else {})
    else:
        sel = p.get("selection") or {}
        props: dict[str, Any] = {"perspective": p.get("name")}
        if shown is not None:
            props["shown"] = shown
        if "query" in sel:
            label = f"Query: {sel['query']}"
            props |= {f"args.{k}": _short(v) for k, v in (sel.get("args") or {}).items()}
        elif "lenses" in sel:
            label = "Lenses: " + ", ".join(sel["lenses"])
            props["combine"] = sel.get("combine", "all")
        else:
            label = "Shown nodes"
        stage("query", label, props)
        if "interest" in p:
            stage("interest", "Interest", _flat(p["interest"]))
        rules = p.get("rules") or []
        if rules:
            stage("rules", f"Rules ({len(rules)})", {"later rules": "override earlier ones"})
            for k, r in enumerate(rules):
                props = {c: _short(v) for c, v in r.items() if c != "match"}
                kind = "FirstRule" if k == 0 else "Rule"
                g.add_node(Node(f"rule:{k}", kind, rule_label(k, r), props))
                if k:
                    g.add_edge(
                        Edge(
                            f"next:{k - 1}",
                            "NEXT",
                            f"rule:{k - 1}",
                            f"rule:{k}",
                            source_port="next",
                            target_port="previous",
                        )
                    )
    shape = next((s for s in ("pose", "nest", "arrangement") if p and s in p), None)
    if shape == "pose":
        pose = p["pose"]
        stage("shape", f"Pose: {pose.get('focus')} on the {pose.get('face')}", _flat(pose))
    elif shape == "nest":
        stage("shape", "Nest", _flat(p["nest"]))
    elif shape == "arrangement":
        stage("shape", "Arrangement", _flat(p["arrangement"]))
    else:
        stage("shape", "Layered layout", settings["layout"])
    if p is not None and "camera" in p:
        stage("camera", "Camera", _flat(p["camera"]))
    note = {} if p is None else {"note": "only without a perspective"}
    stage("roll_out", "Roll-out", {**note, **settings["roll_out"]})
    stage("steps", "Change steps", {f"{k} ms": v for k, v in settings["steps"].items()})
    for a, b in zip(chain, chain[1:], strict=False):
        said = {"label": _step_says(state, b)} if b.startswith("walk:step:") else {}
        g.add_edge(Edge(f"then:{a}>{b}", "THEN", a, b, said))
    if why is not None:
        _add_why(g, why, p)
    if edge is not None:
        g.add_node(Node("edge", "Edge", edge_label_text(edge), _edge_props(edge)))
    return g


def edge_label_text(edge: EdgeWhy) -> str:
    return f"Edge: {edge.source_label} {edge.type} {edge.target_label}"


def _edge_props(edge: EdgeWhy) -> dict[str, Any]:
    props: dict[str, Any] = {
        "type": edge.type,
        "from": f"{edge.source_label} ({edge.source_type})",
        "to": f"{edge.target_label} ({edge.target_type})",
    }
    if edge.count > 1:
        props["edges"] = edge.count
    return props


def walk_label(state: Backstage, part: str) -> str:
    """A walk card's title: ``Focus: Function name=execute``, ``Step 1: CALLS →``."""
    w = state.walk or {}
    if part == "walk:focus":
        f = w.get("focus") or {}
        where = " ".join(f"{k}={_short(v)}" for k, v in (f.get("where") or {}).items())
        if f.get("ids") and not f.get("label"):
            n = len(f["ids"])
            return f"Focus: {n} chosen node" + ("s" if n > 1 else "")
        return f"Focus: {f.get('label', '')} {where}".rstrip()
    k = int(part.rsplit(":", 1)[1])
    s = (w.get("steps") or [])[k]
    keep = f" {s['keep']}" if s.get("keep") else ""
    return f"Step {k + 1}: {s['relationship']} {ARROWS[s.get('direction', 'out')]}{keep}"


def _step_says(state: Backstage, part: str) -> str:
    """The label on the edge into a walk step (always shown, D37): its relationship, way
    and cardinality class, ``CALLS → (few)``."""
    k = int(part.rsplit(":", 1)[1])
    s = ((state.walk or {}).get("steps") or [])[k]
    stats = step_stats(state, k)
    typical = f" ({stats.typical})" if stats is not None else ""
    return f"{s['relationship']} {ARROWS[s.get('direction', 'out')]}{typical}"


def _walk_cards(g: Graph, state: Backstage, rings: Sequence[int] | None) -> list[str]:
    w = state.walk or {}
    f = w.get("focus") or {}
    counts = list(rings or ())

    def ring(k: int) -> dict[str, Any]:
        return {"nodes": counts[k]} if k < len(counts) else {}

    props: dict[str, Any] = {}
    if f.get("label"):
        props["label"] = f["label"]
    props |= {f"where {k}": _short(v) for k, v in (f.get("where") or {}).items()}
    props["limit"] = f.get("limit", 10)
    g.add_node(Node("walk:focus", "Walk", walk_label(state, "walk:focus"), props | ring(0)))
    out = ["walk:focus"]
    for k, s in enumerate(w.get("steps") or []):
        part = f"walk:step:{k}"
        props = {"cap": s.get("cap", 50)}
        stats = step_stats(state, k)
        if stats is not None:
            props["fan-out"] = fan_out_text(stats)
            props["reaches"] = _short(
                ", ".join(
                    f"{t} {n:,}" for t, n in sorted(stats.targets.items(), key=lambda x: -x[1])
                )
            )
        g.add_node(Node(part, "Walk", walk_label(state, part), props | ring(k + 1)))
        out.append(part)
    return out


def _add_why(g: Graph, why: Why, p: Mapping[str, Any] | None) -> None:
    props: dict[str, Any] = {"node": why.node}
    if why.form:
        props["form"] = why.form
    if why.tier:
        props["tier"] = why.tier
    if why.distance is not None:
        props["steps from focus"] = why.distance
    if why.port:
        props["under port"] = why.port
    props["rules"] = ", ".join(f"#{k}" for k in why.rules) or "none matched"
    if why.rolled_out:
        props["rolled out"] = True
    g.add_node(Node("why", "Why", f"Why: {why.label}", props))
    if why.port and "stage:shape" in g:
        g.add_edge(Edge("matched:shape", "MATCHED", "why", "stage:shape"))
    if why.tier and "stage:interest" in g:
        g.add_edge(Edge("matched:interest", "MATCHED", "why", "stage:interest"))
