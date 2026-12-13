"""``resolve``: a perspective and a graph in, every node's and edge's channels out.

The result (``Looks``) is plain data for a renderer. Defaults come from the type registry (a
node type's or edge type's ``style``: ``color``, and for edges ``style``), then the rules apply
in order, later ones overriding earlier ones. Card text is made here, so every renderer shows
the same lines.

An **overlay** (decision D26) adds values to nodes without touching their facts: a results
collection's answers, named by job (``dag-mutation.directness``). Rules' ``where`` and cards see
them as properties. **Lens memberships** (a lens's name -> its member ids) let a rule match
``lens = "..."``; ``highlight`` marks nodes (a lens picked in a host) with a border, over the
rules.

With an ``[arrangement]``, every node also gets a world position (x, y, z), and ``Looks``
carries the camera and the point it orbits (the target), for the renderer to project.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from graphkit_core.model import Edge, Graph, Node, TypeRegistry, brief
from graphkit_core.perspective.arrange import Label, labelled
from graphkit_core.perspective.camera import Camera
from graphkit_core.perspective.compose import Box, nest_layout, pose_layout
from graphkit_core.perspective.format import LINE_STYLES, Interest, Perspective, Rule
from graphkit_core.perspective.palette import palette

CARD_FIELDS = 4
CARD_VALUE = 48  # characters of a value shown on a card
HIGHLIGHT = "#ffb000"  # the border of a highlighted node


@dataclass(frozen=True)
class NodeLook:
    form: str = "name"
    lines: tuple[str, ...] = ()  # text below the name: the type (name-type), fields (card)
    color: str | None = None  # None: the renderer's default
    border_color: str | None = None
    text_color: str | None = None
    opacity: float = 1.0
    tier: str | None = None  # focus, context, background; None without [interest]
    distance: int | None = None  # steps from the focus; None: unreachable or no interest
    depth: float = 0.0  # 0 front, 1 back
    scale: float = 1.0
    desaturate: float = 0.0
    emphasis: str = "none"  # strong, halo, dashed, bold: standing out besides colour (D33)
    position: tuple[float, float, float] | None = None  # world centre; None: no arrangement
    width: float | None = None  # a size a pose gives (D30); None: the renderer's own
    height: float | None = None
    ports: tuple[str, ...] = ()  # a posed focus's ports, in slot order along its face
    port_at: tuple[float, ...] = ()  # where each stands along the face, 0 to 1
    # why it looks so (D32): the perspective's rules that matched it (indices into its rules,
    # node and edge rules counted alike) and, in a pose, the port it stands under
    rules: tuple[int, ...] = ()
    port: str | None = None


@dataclass(frozen=True)
class EdgeLook:
    color: str | None = None
    style: str = "solid"
    opacity: float = 1.0


@dataclass(frozen=True, repr=False)
class Looks:
    perspective: str | None
    nodes: Mapping[str, NodeLook] = field(default_factory=dict)
    edges: Mapping[str, EdgeLook] = field(default_factory=dict)
    focus: tuple[str, ...] = ()  # the focus the tiers were measured from
    camera: Camera | None = None  # set when the perspective arranges the nodes
    target: tuple[float, float, float] = (0.0, 0.0, 0.0)  # the point the camera orbits
    planes: Mapping[str, str] = field(default_factory=dict)  # relation plane -> its axes
    labels: tuple[Label, ...] = ()  # axis titles, band names, rank steps (world positions)
    boxes: tuple[Box, ...] = ()  # containers behind their members (a nest, D30)
    direction: str | None = None  # ports: "vertical" (top and bottom) or "horizontal"

    @property
    def arranged(self) -> bool:
        return self.camera is not None

    def __repr__(self) -> str:  # short: a console echoes it after every gk.use(...)
        shape = ", arranged" if self.arranged else ""
        return (
            f"Looks(perspective={self.perspective!r}, {len(self.nodes)} nodes, "
            f"{len(self.edges)} edges{shape})"
        )


def _colours(look: NodeLook) -> NodeLook:
    """Palette names and aliases in the colour channels, as colours (D33)."""
    p = palette()
    return replace(
        look,
        color=p.hex_of(look.color),
        border_color=p.hex_of(look.border_color),
        text_color=p.hex_of(look.text_color),
    )


def _target(camera: Camera, positions: Mapping, focus: tuple[str, ...]) -> tuple:
    if camera.target == "all":
        ids = list(positions)
    elif camera.target == "focus":
        ids = [f for f in focus if f in positions] or list(positions)
    else:
        ids = [f for f in camera.target if f in positions] or list(positions)
    if not ids:
        return (0.0, 0.0, 0.0)
    return tuple(sum(positions[i][k] for i in ids) / len(ids) for k in range(3))


def _one_of(v: Any, actual: str) -> bool:
    return actual == v if isinstance(v, str) else actual in v


def _holds(cond: Any, props: Mapping[str, Any], prop: str) -> bool:
    present = prop in props and props[prop] is not None
    value = props.get(prop)
    if not isinstance(cond, Mapping):
        return present and value == cond
    op, arg = next(iter(cond.items()))
    if op == "exists":
        return present is arg
    if not present:
        return False
    try:
        if op == "in":
            return value in arg
        if op == "prefix":
            return str(value).startswith(str(arg))
        if op == "contains":
            return str(arg) in str(value)
        if op == "ne":
            return value != arg
        if op == "gt":
            return value > arg
        if op == "ge":
            return value >= arg
        if op == "lt":
            return value < arg
        if op == "le":
            return value <= arg
    except TypeError:  # comparing a number with text: no match
        return False
    return False


def holds(conds: Mapping[str, Any] | None, props: Mapping[str, Any]) -> bool:
    """Whether every condition of a rule's ``where`` holds for these properties."""
    return all(_holds(c, props, p) for p, c in (conds or {}).items())


_where = holds


TIER_DEPTH = {"focus": 0.0, "context": 0.5, "background": 1.0}


def distances(graph: Graph, interest: Interest, focus: Iterable[str]) -> dict[str, int]:
    """Steps from the focus to every node it reaches, walking ``interest.follow`` edges in
    ``interest.direction`` (breadth first, over what the graph holds)."""
    follow = set(interest.follow) if interest.follow is not None else None
    nexts: dict[str, list[str]] = {}
    for e in graph.edges.values():
        if follow is not None and e.type not in follow:
            continue
        if interest.direction in ("out", "both"):
            nexts.setdefault(e.source, []).append(e.target)
        if interest.direction in ("in", "both"):
            nexts.setdefault(e.target, []).append(e.source)
    dist = {f: 0 for f in focus if f in graph}
    frontier = list(dist)
    while frontier:
        step = []
        for n in frontier:
            for m in nexts.get(n, ()):
                if m not in dist:
                    dist[m] = dist[n] + 1
                    step.append(m)
        frontier = step
    return dist


def tier_of(interest: Interest, has_focus: bool, d: int | None) -> str:
    if not has_focus:
        return "context"
    if d == 0:
        return "focus"
    return "context" if d is not None and d <= interest.context else "background"


def _node_matches(
    rule: Rule,
    node: Node,
    selected: set[str],
    tier: str | None,
    props: Mapping[str, Any] | None = None,
    lenses: Mapping[str, Collection[str]] | None = None,
) -> bool:
    m = rule.match
    if "lens" in m:
        names = [m["lens"]] if isinstance(m["lens"], str) else m["lens"]
        if not any(node.id in (lenses or {}).get(n, ()) for n in names):
            return False
    if "tier" in m and (tier is None or not _one_of(m["tier"], tier)):
        return False
    if "type" in m and not _one_of(m["type"], node.type):
        return False
    if "id" in m and not _one_of(m["id"], node.id):
        return False
    if "selected" in m and (node.id in selected) != m["selected"]:
        return False
    return _where(m.get("where"), node.properties if props is None else props)


def _edge_matches(rule: Rule, edge: Edge) -> bool:
    return _one_of(rule.match["edge"], edge.type) and _where(
        rule.match.get("where"), edge.properties
    )


def _short(v: Any) -> str:
    s = " ".join(str(brief(v)).split())
    return s if len(s) <= CARD_VALUE else s[: CARD_VALUE - 1] + "…"


def _lines(
    look: NodeLook, fields: list[str] | None, props: Mapping[str, Any], title: str
) -> tuple[str, ...]:
    if look.form == "name-type":
        return (title,)
    if look.form == "card":
        names = fields if fields is not None else list(props)[:CARD_FIELDS]
        return tuple(f"{k}: {_short(props[k])}" for k in names if k in props)
    return ()


def resolve(
    perspective: Perspective | None,
    graph: Graph,
    types: TypeRegistry | None = None,
    selected: Iterable[str] = (),
    overlay: Mapping[str, Mapping[str, Any]] | None = None,
    lenses: Mapping[str, Collection[str]] | None = None,
    highlight: Collection[str] = (),
    size: Callable[[str], tuple[float, float] | None] | None = None,
) -> Looks:
    """Every node's and edge's look under ``perspective`` (None: the types' defaults only).

    ``overlay``: node id -> values seen as its properties (never written to the graph);
    ``lenses``: lens name -> member ids, for ``lens`` matches; ``highlight``: node ids drawn
    with the highlight border; ``size``: a node's drawn (width, height), which a pose uses to
    keep its nodes apart."""
    overlay = overlay or {}
    marked = set(highlight)
    types = types or TypeRegistry()
    rules = perspective.rules if perspective else ()
    chosen = list(dict.fromkeys(selected))
    interest = perspective.interest if perspective else None
    focus: tuple[str, ...] = ()
    dist: dict[str, int] = {}
    if interest is not None:
        wanted = chosen if interest.focus == "selection" else interest.focus
        focus = tuple(f for f in wanted if f in graph)
        dist = distances(graph, interest, focus)
    nodes: dict[str, NodeLook] = {}
    for node in graph.nodes.values():
        t = types.node_type(node.type)
        look = NodeLook(color=t.style.get("color"))
        tier = None
        if interest is not None:
            d = dist.get(node.id)
            tier = tier_of(interest, bool(focus), d)
            look = replace(look, tier=tier, distance=d, depth=TIER_DEPTH[tier])
        fields: list[str] | None = None
        extra = overlay.get(node.id)
        props = {**node.properties, **extra} if extra else node.properties
        matched: list[int] = []
        for k, rule in enumerate(rules):
            if rule.kind == "node" and _node_matches(rule, node, set(chosen), tier, props, lenses):
                ch = dict(rule.set)
                if "fields" in ch:
                    fields = list(ch.pop("fields"))
                look = replace(look, **ch)
                matched.append(k)
        look = _colours(look)
        if node.id in marked:
            look = replace(look, border_color=HIGHLIGHT, opacity=max(look.opacity, 0.85))
        nodes[node.id] = replace(
            look, lines=_lines(look, fields, props, t.title), rules=tuple(matched)
        )
    edges: dict[str, EdgeLook] = {}
    for edge in graph.edges.values():
        t = types.edge_type(edge.type)
        style = t.style.get("style")
        look = EdgeLook(
            color=t.style.get("color"), style=style if style in LINE_STYLES else "solid"
        )
        for rule in rules:
            if rule.kind == "edge" and _edge_matches(rule, edge):
                look = replace(look, **rule.set)
        look = replace(look, color=palette().hex_of(look.color))
        ends = [nodes[n].opacity for n in (edge.source, edge.target) if n in nodes]
        edges[edge.id] = replace(look, opacity=min([look.opacity, *ends]))
    name = perspective.name if perspective else None
    arrangement = perspective.arrangement if perspective else None
    near = sorted(nodes, key=lambda i: (nodes[i].distance is None, nodes[i].distance or 0))
    if perspective is not None and (perspective.pose or perspective.nest):
        if perspective.pose is not None:
            composed = pose_layout(perspective.pose, graph, near, size)
            if not focus and perspective.pose.focus in graph:
                focus = (perspective.pose.focus,)  # the camera looks at the posed node
        else:
            composed = nest_layout(perspective.nest, graph, near)
        out = {}
        for i, look in nodes.items():
            w, h = composed.sizes.get(i, (None, None))
            out[i] = replace(
                look,
                position=composed.positions.get(i),
                width=w,
                height=h,
                ports=composed.ports.get(i, ()),
                port_at=composed.port_at.get(i, ()),
                port=composed.slot.get(i),
            )
        camera = perspective.camera or Camera()
        target = _target(camera, composed.positions, focus)
        return Looks(
            name,
            out,
            edges,
            focus,
            camera,
            target,
            {},
            (),
            composed.boxes,
            composed.direction,
        )
    if arrangement is None:
        return Looks(name, nodes, edges, focus)
    positions, labels = labelled(arrangement, graph, order=near)
    nodes = {i: replace(look, position=positions.get(i)) for i, look in nodes.items()}
    camera = perspective.camera or Camera()
    target = _target(camera, positions, focus)
    return Looks(name, nodes, edges, focus, camera, target, arrangement.planes, tuple(labels))
