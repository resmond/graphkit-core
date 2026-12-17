"""Arrangement: one world position (x, y, z) per node, each axis bound to a dimension.

An axis is bound to one of:
- **rank** along edge types: the node's layer in a layered walk of those edges (sources first;
  cycles broken as the layered layout breaks them);
- **band** by a property: one step per distinct value, in sorted order (missing values last);
  ``segments`` keeps that many leading path segments ("src/App/Document.cpp", 2 -> "src/App");
- **measure**: a number on the node, scaled to 0 to ``steps``; or, with ``unit``, the number
  itself times ``unit`` steps (a place the data gives, e.g. a control flow's rows).

Unbound axes stay at 0. Nodes can share coordinates, so they take **slots**: two nodes get
different slots when they share the spread coordinate (the spread axis is y unless set) and
also share any other bound axis. Slots fill ``rows`` places along the spread axis, then wrap
into another column, offset along every other bound axis (when none is bound: along x, or y
if x spreads). Each step of an axis is as wide as the most columns or rows it holds, so no
face-on view of a relation plane has two nodes in one place.

``labelled`` also gives **labels** in world coordinates: a title per bound axis, the name of
each band and the number of each rank step, placed just outside the nodes, so a renderer
projects them like nodes (and fades an axis's labels when that axis points at the viewer).

With ``room`` (D65) the arrangement knows the nodes' heights: seen face-on (x across, y down),
a node taller than its place pushes the nodes below it down, so a node that grows (a row opened
in place) makes room rather than covering what is below. It needs the drawn sizes (``size``).

Each pair of bound axes spans a **relation plane**: with x = rank along USES_TYPE and z = rank
along CALLS, the x-y plane shows type use and the z-y plane shows calls.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.model import Graph, ranks

AXES = ("x", "y", "z")
SPACING = {"x": 260.0, "y": 70.0, "z": 260.0}  # scene units per step (spread axis: per slot)
GAP = 1.0  # empty places between steps of the spread axis (bands stand apart)
ROWS = 8  # slots along the spread axis before they wrap into another column
ROOM_GAP = 18.0  # with room: the least gap between a node and the one below it


@dataclass(frozen=True)
class Axis:
    kind: str  # rank, band, measure
    of: str | tuple[str, ...]  # edge types (rank) or a property name (band, measure)
    reverse: bool = False  # rank: targets first
    segments: int | None = None  # band: keep this many path segments
    steps: float = 10.0  # measure: the largest value maps to this many steps
    unit: float | None = None  # measure: the value itself, times this many steps (no scaling)

    @property
    def of_text(self) -> str:
        return ", ".join(self.of) if isinstance(self.of, tuple) else self.of

    def describe(self) -> str:
        of = ", ".join(self.of) if isinstance(self.of, tuple) else self.of
        return f"{self.kind} {of}"


@dataclass(frozen=True)
class Label:
    text: str
    position: tuple[float, float, float]  # world
    axis: str  # x, y or z: the axis it labels
    kind: str = "step"  # step (a band or rank) or title (the axis)


@dataclass(frozen=True)
class Arrangement:
    axes: Mapping[str, Axis] = field(default_factory=dict)  # "x" | "y" | "z" -> Axis
    spread: str = "y"
    spacing: Mapping[str, float] = field(default_factory=lambda: dict(SPACING))
    rows: int = ROWS
    room: bool = False  # nodes taller than their place push what is below them down (D65)

    @property
    def planes(self) -> dict[str, str]:
        """Each relation plane spanned by two bound axes, with what its axes show."""
        bound = [a for a in AXES if a in self.axes]
        return {
            f"{a}{b}": f"{self.axes[a].describe()} / {self.axes[b].describe()}"
            for i, a in enumerate(bound)
            for b in bound[i + 1 :]
        }


def _band_key(value: Any, segments: int | None) -> str | None:
    if value is None:
        return None
    s = str(value)
    if segments is not None:
        s = "/".join(s.split("/")[:segments])
    return s


def coordinates(axis: Axis, graph: Graph, ids: list[str]) -> dict[str, float]:
    """Each node's coordinate along ``axis``, in steps."""
    if axis.kind == "rank":
        types = set(axis.of)
        pairs = [
            (e.target, e.source) if axis.reverse else (e.source, e.target)
            for e in graph.edges.values()
            if e.type in types
        ]
        return {k: float(v) for k, v in ranks(ids, pairs).items()}
    if axis.kind == "band":
        keys = {i: _band_key(graph.node(i).properties.get(axis.of), axis.segments) for i in ids}
        order = sorted({k for k in keys.values() if k is not None})
        index = {k: n for n, k in enumerate(order)}
        return {i: float(index[k]) if k is not None else float(len(order)) for i, k in keys.items()}
    values = {}
    for i in ids:
        v = graph.node(i).properties.get(axis.of)
        values[i] = float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None
    if axis.unit is not None:
        return {i: 0.0 if v is None else v * axis.unit for i, v in values.items()}
    known = [v for v in values.values() if v is not None]
    lo, hi = (min(known), max(known)) if known else (0.0, 0.0)
    span = (hi - lo) or 1.0
    return {i: 0.0 if v is None else (v - lo) / span * axis.steps for i, v in values.items()}


def band_names(axis: Axis, graph: Graph, ids: list[str]) -> list[str]:
    """A band axis's step names, in coordinate order ("(none)" last when a value is missing)."""
    keys = [_band_key(graph.node(i).properties.get(axis.of), axis.segments) for i in ids]
    names = sorted({k for k in keys if k is not None})
    return names + (["(none)"] if None in keys else [])


Size = Callable[[str], "tuple[float, float] | None"]


def arrange(
    arrangement: Arrangement,
    graph: Graph,
    order: list[str] | None = None,
    size: Size | None = None,
) -> dict[str, tuple[float, float, float]]:
    """World positions (node centres) for every node of ``graph``. ``order`` says which nodes
    take the first slots (e.g. the focus first); the rest follow in graph order. ``size``: each
    node's drawn (width, height), for an arrangement with ``room``."""
    return labelled(arrangement, graph, order, size)[0]


def make_room(
    positions: Mapping[str, tuple[float, float, float]], size: Size, gap: float = ROOM_GAP
) -> dict[str, tuple[float, float, float]]:
    """``positions`` (centres) with room made, seen face-on (x across, y down): the nodes are
    taken a row at a time (the same y), top first; a row moves down until it clears every node
    above it that it overlaps across, and every row below moves with it. Nothing moves up, so a
    node keeps its place when nothing above it grew."""
    rows: dict[float, list[str]] = defaultdict(list)
    for i, p in positions.items():
        rows[p[1]].append(i)
    out: dict[str, tuple[float, float, float]] = {}
    placed: list[tuple[float, float, float]] = []  # left, right, bottom of the nodes so far
    shift = 0.0
    for y in sorted(rows):
        boxes = []
        for i in rows[y]:
            x, _, z = positions[i]
            w, h = size(i) or (0.0, 0.0)
            boxes.append((i, x, z, w, h))
        need = 0.0
        for _, x, _, w, h in boxes:
            top = y + shift - h / 2
            for left, right, bottom in placed:
                if left < x + w / 2 and x - w / 2 < right:
                    need = max(need, bottom + gap - top)
        shift += need
        for i, x, z, w, h in boxes:
            out[i] = (x, y + shift, z)
            placed.append((x - w / 2, x + w / 2, y + shift + h / 2))
    return out


def labelled(
    arrangement: Arrangement,
    graph: Graph,
    order: list[str] | None = None,
    size: Size | None = None,
) -> tuple[dict[str, tuple[float, float, float]], list[Label]]:
    """``arrange``'s positions, and labels for the axes, bands and rank steps."""
    ids = list(dict.fromkeys([*(order or []), *graph.nodes]))
    ids = [i for i in ids if i in graph]
    coord = {a: coordinates(ax, graph, ids) for a, ax in arrangement.axes.items()}
    s = arrangement.spread
    others = [a for a in AXES if a in coord and a != s]
    along = coord.get(s, dict.fromkeys(ids, 0.0))
    # slots: different whenever two nodes share the spread coordinate and another bound axis
    used: dict[tuple, set[int]] = defaultdict(set)
    slot: dict[str, int] = {}
    for i in ids:
        groups = [(a, along[i], coord[a][i]) for a in others] or [("", along[i])]
        taken = set().union(*(used[g] for g in groups))
        k = next(n for n in range(len(ids) + 1) if n not in taken)
        slot[i] = k
        for g in groups:
            used[g].add(k)
    rows = max(1, arrangement.rows)
    row = {i: slot[i] % rows for i in ids}
    col = {i: slot[i] // rows for i in ids}
    wrap = others or [next(a for a in AXES if a != s)]  # axes the columns step along
    places: dict[str, dict[str, float]] = {}  # axis -> node -> places from the origin
    starts: dict[str, dict[float, float]] = {}  # axis -> step coordinate -> its first place
    for a in AXES:
        c = coord.get(a)
        inner = row if a == s else (col if a in wrap else None)
        if c is None or inner is None:
            places[a] = {i: (c or {}).get(i, 0.0) + (inner or {}).get(i, 0) for i in ids}
            continue
        if arrangement.axes[a].kind == "measure":  # continuous: no steps to widen
            places[a] = {i: c[i] + inner[i] for i in ids}
            continue
        width: dict[float, int] = defaultdict(int)
        for i in ids:
            width[c[i]] = max(width[c[i]], inner[i] + 1)
        start, at = {}, 0.0
        for v in sorted(width):
            start[v] = at
            at += width[v] + (GAP if a == s else 0.0)
        places[a] = {i: start[c[i]] + inner[i] for i in ids}
        starts[a] = start
    pitch = arrangement.spacing
    out = {}
    for i in ids:
        out[i] = tuple(places[a][i] * pitch[a] for a in AXES)
    if arrangement.room and size is not None:
        out = make_room(out, size)
    return out, _labels(arrangement, graph, ids, out, starts, wrap)


def _labels(
    arrangement: Arrangement,
    graph: Graph,
    ids: list[str],
    pos: Mapping[str, tuple[float, float, float]],
    starts: Mapping[str, Mapping[float, float]],
    wrap: list[str],
) -> list[Label]:
    if not pos:
        return []
    s, pitch = arrangement.spread, arrangement.spacing
    k = {a: n for n, a in enumerate(AXES)}
    low = [min(p[n] for p in pos.values()) for n in range(3)]
    high = [max(p[n] for p in pos.values()) for n in range(3)]
    out: list[Label] = []
    for a, axis in arrangement.axes.items():
        # labels stand outside the nodes: bands of the spread axis to the side, other steps above
        # bands of the spread axis stand back along every other axis (beside the rows from
        # any side); other axes' steps stand above the nodes, along the spread axis
        # each other axis has its own row of steps (x nearest), its title a row above
        base = list(low)
        row = (
            1.5 + 0.9 * [b for b in AXES if b in arrangement.axes and b != s].index(a) * 2
            if a != s
            else 1.0
        )
        for side in wrap if a == s else [s]:
            base[k[side]] -= row * pitch[side]
        names: list[str] = []
        if axis.kind == "band":
            names = band_names(axis, graph, ids)
        for v, place in sorted(starts.get(a, {}).items()):
            text = names[int(v)] if names and int(v) < len(names) else f"{axis.of_text} {int(v)}"
            p = list(base)
            p[k[a]] = place * pitch[a]
            out.append(Label(text, (p[0], p[1], p[2]), a))
        p = list(base)
        if a == s:  # beyond the last band
            p[k[a]] = high[k[a]] + pitch[a]
        else:  # mid-axis, a row above its steps
            p[k[a]] = (low[k[a]] + high[k[a]]) / 2
            p[k[s]] -= 0.9 * pitch[s]
        out.append(Label(f"{a}: {axis.describe()}", (p[0], p[1], p[2]), a, "title"))
    return out
