"""Composed layouts (D30, experimental): a **pose** for a focus node and **nests** of containers.

Both give every node a world position (z = 0), as an arrangement does, so a renderer projects
and glides them the same way; a perspective has an ``[arrangement]``, a ``[pose]`` or a
``[nest]``, one of them.

**Pose.** The focus stands on one side of the view, its connections fanned out from one face:

- ``face = "top"``: the focus across the top, its out ports along its bottom edge, and below
  each port the nodes it reaches through it (what it uses, by category);
- ``"bottom"``: the focus across the bottom, in ports along its top, the nodes that reach it
  above (what calls it);
- ``"left"`` / ``"right"``: the same sideways, the focus tall, its ports down one side.

A port is the ``source_port`` (or ``target_port``) of the edges between the focus and the
others, in the order the edges come; a node stands under the port its heaviest edges use
(``weight``: an edge property, 1 when missing). Each port has a slot of equal width; nodes not
connected to the focus stand after the last slot. The focus gets a size that spans the slots,
and its ports' order (``NodeLook.ports``); the renderer puts those ports at the slots' centres
and draws them on the face (``direction``: vertical for top and bottom, else horizontal).

**Nest.** Containers within containers, drawn as boxes behind their members:

- ``by``: properties, outermost first; each value is a **virtual container** (a box with a
  title), e.g. ``by = ["layer"]`` puts each layer's components in a box of its own;
- ``contains``: edge types whose source contains its target, a **real container**: its own
  node heads its box, its members are laid out inside (and may contain others in turn).

``direction``: how each level lays out what it holds, outermost first (the last repeats):
``row`` (left to right, a new row after ``wrap``) or ``column`` (top to bottom, a new column
after ``wrap``).
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.model import Graph

FACES = ("top", "bottom", "left", "right")
DIRECTIONS = ("row", "column")
POSE_KEYS = ("focus", "face", "weight", "spacing", "gap", "stack")
NEST_KEYS = ("by", "contains", "direction", "wrap", "spacing", "pad")
OTHER = "(other)"  # the slot of nodes not connected to the focus


class ComposeError(ValueError):
    pass


@dataclass(frozen=True)
class Box:
    """A container drawn behind its members (world coordinates, y down)."""

    x0: float
    y0: float
    x1: float
    y1: float
    title: str = ""  # a virtual container's name; "" when a node heads the box
    depth: int = 0  # 0 outermost
    node: str | None = None  # the real container's node id


@dataclass(frozen=True)
class Composed:
    positions: Mapping[str, tuple[float, float, float]] = field(default_factory=dict)
    sizes: Mapping[str, tuple[float | None, float | None]] = field(default_factory=dict)
    ports: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    boxes: tuple[Box, ...] = ()
    direction: str = "horizontal"


@dataclass(frozen=True)
class Pose:
    focus: str
    face: str = "top"
    weight: str = "n"
    spacing: Mapping[str, float] = field(default_factory=lambda: {"x": 220.0, "y": 90.0})
    gap: float = 170.0  # from the focus's centre to the first row (or column) of nodes
    stack: int = 6  # nodes in a port's column (top, bottom) or row (left, right) before wrapping

    def to_dict(self) -> dict[str, Any]:
        return {
            "focus": self.focus,
            "face": self.face,
            "weight": self.weight,
            "spacing": dict(self.spacing),
            "gap": self.gap,
            "stack": self.stack,
        }


@dataclass(frozen=True)
class Nest:
    by: tuple[str, ...] = ()
    contains: tuple[str, ...] = ()
    direction: tuple[str, ...] = ("column", "row")
    wrap: tuple[int, ...] = (8,)
    spacing: Mapping[str, float] = field(default_factory=lambda: {"x": 210.0, "y": 80.0})
    pad: float = 24.0

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.by:
            out["by"] = list(self.by)
        if self.contains:
            out["contains"] = list(self.contains)
        return out | {
            "direction": list(self.direction),
            "wrap": list(self.wrap),
            "spacing": dict(self.spacing),
            "pad": self.pad,
        }


# ---- parsing ------------------------------------------------------------------------------
def _num(where: str, v: Any, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not lo <= v <= hi:
        raise ComposeError(f"{where}: a number from {lo:g} to {hi:g}")
    return float(v)


def _int(where: str, v: Any, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ComposeError(f"{where}: a whole number from {lo} to {hi}")
    return v


def _names(where: str, v: Any) -> tuple[str, ...]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ComposeError(f"{where}: a name, or a list of them")
    return tuple(v)


def _spacing(where: str, raw: Any, default: Mapping[str, float]) -> dict[str, float]:
    if not isinstance(raw, Mapping) or set(raw) - {"x", "y"}:
        raise ComposeError(f"{where}: a table with x and y")
    return {a: _num(f"{where}.{a}", raw.get(a, default[a]), 10, 5000) for a in ("x", "y")}


def parse_pose(raw: Any) -> Pose:
    if not isinstance(raw, Mapping):
        raise ComposeError(f"pose: a table with {', '.join(POSE_KEYS)}")
    unknown = sorted(set(raw) - set(POSE_KEYS))
    if unknown:
        raise ComposeError(f"pose: unknown {unknown}; keys: {', '.join(POSE_KEYS)}")
    focus = raw.get("focus")
    if not isinstance(focus, str) or not focus:
        raise ComposeError("pose.focus: a node id (or a '{param}')")
    face = raw.get("face", "top")
    if face not in FACES:
        raise ComposeError(f"pose.face: one of {', '.join(FACES)}")
    weight = raw.get("weight", "n")
    if not isinstance(weight, str):
        raise ComposeError("pose.weight: an edge property's name")
    d = Pose(focus)
    return Pose(
        focus,
        face,
        weight,
        _spacing("pose.spacing", raw.get("spacing", {}), d.spacing),
        _num("pose.gap", raw.get("gap", d.gap), 20, 5000),
        _int("pose.stack", raw.get("stack", d.stack), 1, 100),
    )


def parse_nest(raw: Any) -> Nest:
    if not isinstance(raw, Mapping):
        raise ComposeError(f"nest: a table with {', '.join(NEST_KEYS)}")
    unknown = sorted(set(raw) - set(NEST_KEYS))
    if unknown:
        raise ComposeError(f"nest: unknown {unknown}; keys: {', '.join(NEST_KEYS)}")
    by = _names("nest.by", raw["by"]) if "by" in raw else ()
    contains = _names("nest.contains", raw["contains"]) if "contains" in raw else ()
    if not by and not contains:
        raise ComposeError("nest: by (properties) or contains (edge types), or both")
    d = Nest()
    direction = _names("nest.direction", raw.get("direction", list(d.direction)))
    if any(x not in DIRECTIONS for x in direction):
        raise ComposeError(f"nest.direction: each one of {', '.join(DIRECTIONS)}")
    wrap = raw.get("wrap", list(d.wrap))
    wrap = [wrap] if isinstance(wrap, int) and not isinstance(wrap, bool) else wrap
    if not isinstance(wrap, list) or not wrap:
        raise ComposeError("nest.wrap: a whole number, or one per level")
    return Nest(
        by,
        contains,
        direction,
        tuple(_int("nest.wrap", w, 1, 1000) for w in wrap),
        _spacing("nest.spacing", raw.get("spacing", {}), d.spacing),
        _num("nest.pad", raw.get("pad", d.pad), 0, 500),
    )


# ---- pose ---------------------------------------------------------------------------------
def pose_layout(pose: Pose, graph: Graph, order: Iterable[str] = ()) -> Composed:
    """The focus and its connections fanned out from one face (see the module's doc)."""
    ids = [i for i in dict.fromkeys([*order, *graph.nodes]) if i in graph]
    if not ids:
        return Composed()
    focus = pose.focus if pose.focus in graph else ids[0]
    weights: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    ports: list[str] = []
    for e in graph.edges.values():
        if e.source == focus and e.target != focus:
            other, port = e.target, e.source_port or "out"
        elif e.target == focus and e.source != focus:
            other, port = e.source, e.target_port or "in"
        else:
            continue
        if port not in ports:
            ports.append(port)
        w = e.properties.get(pose.weight, 1)
        weights[other][port] += float(w) if isinstance(w, int | float) else 1.0
    groups: dict[str, list[str]] = {p: [] for p in ports}
    rest: list[str] = []
    for i in ids:
        if i == focus:
            continue
        w = weights.get(i)
        if not w:
            rest.append(i)
            continue
        best = max(ports, key=lambda p: (w.get(p, 0.0), -ports.index(p)))
        groups[best].append(i)
    total = {i: sum(w.values()) for i, w in weights.items()}
    for p in ports:
        groups[p].sort(key=lambda i: (-total[i], ids.index(i)))
    slots = [(p, groups[p]) for p in ports]  # a port none stands under keeps its slot
    if rest:
        slots.append((OTHER, rest))
    sx, sy = pose.spacing["x"], pose.spacing["y"]
    s = pose.stack
    sideways = pose.face in ("left", "right")
    deep = max((math.ceil(len(m) / s) for _, m in slots), default=1)  # columns per slot
    tall = max((min(len(m), s) for _, m in slots), default=1)  # rows per slot
    ported = [p for p, _ in slots if p != OTHER]
    positions: dict[str, tuple[float, float, float]] = {focus: (0.0, 0.0, 0.0)}
    if not sideways:
        slot = max(deep, 1) * sx
        extent = max(len(ported), 1) * slot
        sign = 1.0 if pose.face == "top" else -1.0
        for k, (_, members) in enumerate(slots):
            cx = -extent / 2 + (k + 0.5) * slot
            cols = math.ceil(len(members) / s)
            for t, i in enumerate(members):
                col, row = divmod(t, s)
                x = cx + (col - (cols - 1) / 2) * sx
                positions[i] = (x, sign * (pose.gap + row * sy), 0.0)
        sizes = {focus: (extent - 0.15 * sx, None)}
    else:
        slot = max(tall, 1) * sy
        extent = max(len(ported), 1) * slot
        sign = 1.0 if pose.face == "left" else -1.0
        for k, (_, members) in enumerate(slots):
            cy = -extent / 2 + (k + 0.5) * slot
            rows = min(len(members), s)
            for t, i in enumerate(members):
                col, row = divmod(t, s)
                y = cy + (row - (rows - 1) / 2) * sy
                positions[i] = (sign * (pose.gap + col * sx), y, 0.0)
        sizes = {focus: (None, extent - 0.15 * sy)}
    return Composed(
        positions,
        sizes,
        {focus: tuple(ported)},
        (),
        "horizontal" if sideways else "vertical",
    )


# ---- nest ---------------------------------------------------------------------------------
@dataclass
class _Item:
    key: str
    node: str | None = None  # a node (a leaf, or the head of a real container)
    title: str = ""  # a virtual container's name
    children: list[_Item] = field(default_factory=list)
    w: float = 0.0
    h: float = 0.0
    at: list[tuple[float, float]] = field(default_factory=list)  # children's top-left corners


def _tree(nest: Nest, graph: Graph, ids: list[str]) -> list[_Item]:
    parent: dict[str, str] = {}
    if nest.contains:
        kinds = set(nest.contains)
        for e in graph.edges.values():
            if e.type not in kinds or e.target in parent or e.source == e.target:
                continue
            if e.source not in graph or e.target not in graph:
                continue
            p = e.source  # a node never contains its own ancestor: such an edge is skipped
            while p is not None and p != e.target:
                p = parent.get(p)
            if p is None:
                parent[e.target] = e.source
    items = {i: _Item(i, node=i) for i in ids}
    for child, p in parent.items():
        if child in items and p in items:
            items[p].children.append(items[child])
    roots = [items[i] for i in ids if i not in parent or parent[i] not in items]
    if not nest.by:
        return roots

    def group(members: list[_Item], level: int, path: str) -> list[_Item]:
        if level >= len(nest.by):
            return members
        prop = nest.by[level]
        boxes: dict[str, _Item] = {}
        loose: list[_Item] = []
        for m in members:
            v = graph.node(m.node).properties.get(prop) if m.node else None
            if v is None:
                loose.append(m)
                continue
            key = str(v)
            if key not in boxes:
                boxes[key] = _Item(f"{path}{prop}={key}", title=key)
            boxes[key].children.append(m)
        for b in boxes.values():
            b.children = group(b.children, level + 1, b.key + "/")
        return [boxes[k] for k in sorted(boxes)] + loose

    return group(roots, 0, "")


def nest_layout(nest: Nest, graph: Graph, order: Iterable[str] = ()) -> Composed:
    """Containers within containers (see the module's doc)."""
    ids = [i for i in dict.fromkeys([*order, *graph.nodes]) if i in graph]
    if not ids:
        return Composed()
    sx, sy, pad = nest.spacing["x"], nest.spacing["y"], nest.pad

    def direction(level: int) -> str:
        return nest.direction[min(level, len(nest.direction) - 1)]

    def wrap(level: int) -> int:
        return nest.wrap[min(level, len(nest.wrap) - 1)]

    def measure(item: _Item, level: int) -> None:
        """Sizes bottom-up; children's corners relative to the item's inner top-left."""
        if not item.children:
            item.w, item.h = sx, sy
            return
        for c in item.children:
            measure(c, level + 1)
        head = sy if item.node else 0.6 * sy  # the heading node, or the title
        item.at, w, h = _flow(item.children, direction(level + 1), wrap(level + 1), pad)
        item.w = max(w, sx if item.node else 0.0) + 2 * pad
        item.h = h + head + 2 * pad
        item.at = [(x + pad, y + head + pad) for x, y in item.at]

    roots = _tree(nest, graph, ids)
    for r in roots:
        measure(r, 0)
    at, _, _ = _flow(roots, direction(0), wrap(0), 2 * pad)
    positions: dict[str, tuple[float, float, float]] = {}
    boxes: list[Box] = []

    def place(item: _Item, x: float, y: float, depth: int) -> None:
        if not item.children:
            positions[item.node] = (x + sx / 2, y + sy / 2, 0.0)
            return
        boxes.append(Box(x, y, x + item.w, y + item.h, item.title, depth, item.node))
        if item.node:
            positions[item.node] = (x + pad + sx / 2, y + pad + sy / 2, 0.0)
        for c, (cx, cy) in zip(item.children, item.at, strict=True):
            place(c, x + cx, y + cy, depth + 1)

    for r, (x, y) in zip(roots, at, strict=True):
        place(r, x, y, 0)
    return Composed(positions, {}, {}, tuple(boxes), "horizontal")


def _flow(
    items: list[_Item], how: str, wrap: int, gap: float
) -> tuple[list[tuple[float, float]], float, float]:
    """Top-left corners for items laid out in rows (or columns) of ``wrap``; the extent."""
    corners: list[tuple[float, float]] = []
    lines = [items[i : i + wrap] for i in range(0, len(items), wrap)]
    if how == "row":
        y, width = 0.0, 0.0
        for line in lines:
            x = 0.0
            for it in line:
                corners.append((x, y))
                x += it.w + (gap if it.children else 0.0)
            width = max(width, x)
            y += max(it.h for it in line) + (gap if any(it.children for it in line) else 0.0)
        return corners, width, y
    x, height = 0.0, 0.0
    for line in lines:
        y = 0.0
        for it in line:
            corners.append((x, y))
            y += it.h + (gap if it.children else 0.0)
        height = max(height, y)
        x += max(it.w for it in line) + (gap if any(it.children for it in line) else 0.0)
    return corners, x, height
