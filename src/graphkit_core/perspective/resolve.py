"""``resolve``: a perspective and a graph in, every node's and edge's channels out.

The result (``Looks``) is plain data for a renderer. Defaults come from the type registry (a
node type's or edge type's ``style``: ``color``, and for edges ``style``), then the rules apply.
They are order-free (D65), as CSS: a rule anchored to an id beats one with a condition (where,
tier, lens, selected, intent), a condition beats a type, a type beats a supertype, a supertype
beats any other; between rules equally specific, the layer decides
(graph type < intent < the person), and only between rules equal in both the later one in the
file. Card text is made here, so every renderer shows the same lines. A node a composite rule
made (``compose_rules``) is drawn in its form, with its rows.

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

from graphkit_core.model import Edge, EdgeType, Graph, Node, NodeType, TypeRegistry, brief
from graphkit_core.perspective.arrange import Label, labelled
from graphkit_core.perspective.camera import Camera
from graphkit_core.perspective.compose import Box, nest_layout, pose_layout
from graphkit_core.perspective.compose_rules import PRESENTED
from graphkit_core.perspective.format import LINE_STYLES, Interest, Perspective, Rule
from graphkit_core.perspective.palette import palette

CARD_FIELDS = 4
CARD_VALUE = 48  # characters of a value shown on a card
HIGHLIGHT = "#ffb000"  # the border of a highlighted node


@dataclass(frozen=True)
class Row:
    """One row of a node a composite rule made (a repeat form): its text, its mark, what is
    folded into the mark, and whether it was moved up from where the graph has it."""

    text: str
    mark: str | None = None
    folds: tuple[str, ...] = ()
    moved: str | None = None  # "up": shown earlier than the graph has it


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
    outline: str | None = None  # box, cylinder, pill, diamond, hexagon; None: the view's own
    note: str = ""  # shown under the node when the view is close or it is selected
    rows: tuple[Row, ...] = ()  # form repeat: the rows of a composite rule's node (D65)
    rule: str | None = None  # the composite rule that made the node
    entry: str = "facing"  # the side where lines come in: facing, top, left, right, bottom
    exit: str = "facing"  # the side where lines leave
    rich: bool = False  # drawn as a rich node (D67): set by rules; the cursor's by default


@dataclass(frozen=True)
class EdgeLook:
    color: str | None = None
    style: str = "solid"
    opacity: float = 1.0
    attach: str | None = None  # facing: the line ignores its ends' entry and exit (a note line)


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


def supertypes(node: Node, types: TypeRegistry | None = None) -> tuple[str, ...]:
    """What the node is besides its type: its type's ``supertype`` style, followed up, and the
    other labels the source gave it."""
    out: list[str] = []
    t = types.node_type(node.type).style.get("supertype") if types is not None else None
    while isinstance(t, str) and t and t not in out:
        out.append(t)
        t = types.node_type(t).style.get("supertype")
    out += [x for x in node.labels if x != node.type and x not in out]
    return tuple(out)


def in_order(rules: tuple[Rule, ...]) -> list[tuple[int, Rule]]:
    """The rules with their indices, in the order they apply (the last one applied wins): by
    specificity, then layer, then their place in the file (D65)."""
    return sorted(enumerate(rules), key=lambda kr: (*kr[1].weight, kr[0]))


def _node_matches(
    rule: Rule,
    node: Node,
    selected: bool,
    tier: str | None,
    props: Mapping[str, Any] | None = None,
    lenses: Mapping[str, Collection[str]] | None = None,
    intent: str | None = None,
    above: tuple[str, ...] = (),
) -> bool:
    m = rule.match
    if "intent" in m and (intent is None or not _one_of(m["intent"], intent)):
        return False
    if "supertype" in m:
        wanted = [m["supertype"]] if isinstance(m["supertype"], str) else m["supertype"]
        if not any(t in above for t in wanted):
            return False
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
    if "selected" in m and selected != m["selected"]:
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
    form: str, fields: list[str] | None, props: Mapping[str, Any], title: str
) -> tuple[str, ...]:
    if form == "name-type":
        return (title,)
    if form == "card":
        names = fields if fields is not None else list(props)[:CARD_FIELDS]
        return tuple(f"{k}: {_short(props[k])}" for k in names if k in props)
    return ()


def node_look(
    rules: tuple[Rule, ...],
    node: Node,
    kind: NodeType,
    *,
    selected: bool = False,
    tier: str | None = None,
    distance: int | None = None,
    extra: Mapping[str, Any] | None = None,
    lenses: Mapping[str, Collection[str]] | None = None,
    marked: bool = False,
    intent: str | None = None,
    types: TypeRegistry | None = None,
) -> NodeLook:
    """One node's look: its type's colour, then every rule that matches, in the order of their
    weight (``in_order``). ``intent``: the rule set chosen; ``types``: for supertypes. (Where it
    stands, and the size a pose gives it, are ``arranged_looks``'s.)"""
    presented = node.properties.get(PRESENTED) if node.computed else None
    if not isinstance(presented, Mapping):
        presented = None
    ch: dict[str, Any] = {"color": kind.style.get("color")}
    if presented is not None and presented.get("color"):
        ch["color"] = presented["color"]
    if tier is not None:
        ch |= {"tier": tier, "distance": distance, "depth": TIER_DEPTH[tier]}
    props = {**node.properties, **extra} if extra else node.properties
    above = supertypes(node, types)
    matched = []
    for k, rule in in_order(rules):
        if rule.kind == "node" and _node_matches(
            rule, node, selected, tier, props, lenses, intent, above
        ):
            ch.update(rule.set)
            matched.append(k)
    matched.sort()
    fields = ch.pop("fields", None)
    note = ch.pop("note", None)
    if note is not None:
        value = props.get(note)
        ch["note"] = "" if value is None else str(value)
    if presented is not None:
        ch["form"] = presented.get("form", "repeat")
        ch["rule"] = presented.get("rule")
        ch["rows"] = tuple(
            Row(
                str(r.get("text", "")),
                r.get("mark"),
                tuple(str(f) for f in r.get("folds") or ()),
                r.get("moved"),
            )
            for r in presented.get("rows") or ()
        )
    hex_of = palette().hex_of  # names and aliases, as colours (D33)
    for c in ("color", "border_color", "text_color"):
        if ch.get(c) is not None:
            ch[c] = hex_of(ch[c])
    if marked:
        ch |= {"border_color": HIGHLIGHT, "opacity": max(ch.get("opacity", 1.0), 0.85)}
    form = ch.get("form", NodeLook.form)
    lines = _lines(form, None if fields is None else list(fields), props, kind.title)
    return NodeLook(**ch, lines=lines, rules=tuple(matched))


def edge_look(
    rules: tuple[Rule, ...], edge: Edge, kind: EdgeType, ends: Iterable[float] = ()
) -> EdgeLook:
    """One edge's look; never more opaque than the fainter of its ``ends``."""
    style = kind.style.get("style")
    ch: dict[str, Any] = {
        "color": kind.style.get("color"),
        "style": style if style in LINE_STYLES else "solid",
        "opacity": 1.0,
    }
    for rule in rules:
        if rule.kind == "edge" and _edge_matches(rule, edge):
            ch.update(rule.set)
    ch["color"] = palette().hex_of(ch["color"])
    ch["opacity"] = min([ch["opacity"], *ends])
    return EdgeLook(**ch)


def focus_of(
    interest: Interest | None, selected: Iterable[str], here: Collection[str]
) -> tuple[str, ...]:
    """The focus nodes that are ``here``: the selected ones, or those the interest lists. A
    listed entry that is no node id here names nodes by their label, exactly (``{target}`` given
    as ``App::DocumentObject``); ``here`` must then map ids to nodes."""
    if interest is None:
        return ()
    if interest.focus == "selection":
        return tuple(f for f in dict.fromkeys(selected) if f in here)
    out: list[str] = []
    names: dict[str, list[str]] | None = None
    for f in interest.focus:
        if f in here:
            out.append(f)
            continue
        if names is None:
            names = _by_label(here)
        out.extend(names.get(f, ()))
    return tuple(dict.fromkeys(out))


def _by_label(here: Collection[str]) -> dict[str, list[str]]:
    """Node ids by label, for a mapping of ids to nodes (a ``Node``, or what holds one as
    ``fact``); empty for a bare collection of ids."""
    out: dict[str, list[str]] = {}
    if not isinstance(here, Mapping):
        return out
    for i, n in here.items():
        label = getattr(n, "label", None) or getattr(getattr(n, "fact", None), "label", None)
        if isinstance(label, str) and label:
            out.setdefault(label, []).append(i)
    return out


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
    """Every node's and edge's look under ``perspective`` (None: the types' defaults only),
    worked out afresh. (``graphkit_core.live`` keeps them, and works out only what changed.)

    ``overlay``: node id -> values seen as its properties (never written to the graph);
    ``lenses``: lens name -> member ids, for ``lens`` matches; ``highlight``: node ids drawn
    with the highlight border; ``size``: a node's drawn (width, height), which a pose uses to
    keep its nodes apart."""
    overlay, marked = overlay or {}, set(highlight)
    types = types or TypeRegistry()
    rules = perspective.in_force if perspective else ()
    intent = perspective.chosen if perspective else None
    selected = list(selected)
    chosen = set(selected)
    interest = perspective.interest if perspective else None
    focus = focus_of(interest, selected, graph.nodes)
    dist = distances(graph, interest, focus) if interest is not None else {}
    nodes = {}
    for node in graph.nodes.values():
        d = dist.get(node.id)
        nodes[node.id] = node_look(
            rules,
            node,
            types.node_type(node.type),
            selected=node.id in chosen,
            tier=None if interest is None else tier_of(interest, bool(focus), d),
            distance=d,
            extra=overlay.get(node.id),
            lenses=lenses,
            marked=node.id in marked,
            intent=intent,
            types=types,
        )
    edges = {}
    for edge in graph.edges.values():
        ends = (nodes[edge.source].opacity, nodes[edge.target].opacity)
        edges[edge.id] = edge_look(rules, edge, types.edge_type(edge.type), ends)
    return arranged_looks(perspective, graph, nodes, edges, focus, size)


def arranged_looks(
    perspective: Perspective | None,
    graph: Graph,
    nodes: Mapping[str, NodeLook],
    edges: Mapping[str, EdgeLook],
    focus: tuple[str, ...],
    size: Callable[[str], tuple[float, float] | None] | None = None,
) -> Looks:
    """The nodes' and edges' looks together, and what belongs to the whole: each node's place
    when the perspective arranges them, the camera, labels and containers."""
    if perspective is None or not perspective.arranges:
        return Looks(perspective.name if perspective else None, nodes, edges, focus)
    name, arrangement = perspective.name, perspective.arrangement
    near = sorted(nodes, key=lambda i: (nodes[i].distance is None, nodes[i].distance or 0))
    if perspective.pose or perspective.nest:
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
    below = [  # a path that leaves at a bottom into a top: what follows stands below (D65)
        (e.source, e.target)
        for e in graph.edges.values()
        if e.source in nodes
        and e.target in nodes
        and nodes[e.source].exit == "bottom"
        and nodes[e.target].entry == "top"
        and (edges.get(e.id) is None or edges[e.id].attach != "facing")
    ]
    positions, labels = labelled(arrangement, graph, order=near, size=size, below=below)
    nodes = {i: replace(look, position=positions.get(i)) for i, look in nodes.items()}
    camera = perspective.camera or Camera()
    target = _target(camera, positions, focus)
    return Looks(name, nodes, edges, focus, camera, target, arrangement.planes, tuple(labels))
