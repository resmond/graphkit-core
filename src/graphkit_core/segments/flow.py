"""Layered flow: each item in the layer after the last one that leads to it, left to right.

The places are ``layered_layout``'s. What this adds is the common form and, on request, clear links:
a link that passes other layers runs level through a gap between their items, not behind them.

How a clear link finds its way:
  1. The items of a part (what hangs together) that share an x are a column. A layer that wraps is
     several columns, so nothing here needs to know that it did.
  2. Between two columns there is always free room, so a link may slant there.
  3. In a column there is room above, below and between the items. For each column it passes, a link
     takes the gap nearest to the straight way on to its target, and runs level through it.
  4. Links that share a gap are spread over it. Many of them lie close together.
  5. Links leave on the right and enter on the left, always. One that goes back turns round beside
     its source, passes every column on the way, its own two included, and turns again.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise
from typing import NamedTuple

from graphkit_core.model.framing import Rect
from graphkit_core.model.layout import Size, layered_layout
from graphkit_core.segments.form import Course, Join, Point, Shape

Link = tuple[str, str]


def flow(
    items: Iterable[str],
    links: Iterable[Link],
    size: Size,
    *,
    clear: bool = False,
    layer_gap: float = 80.0,
    item_gap: float = 30.0,
    part_gap: float = 80.0,
    aspect: float | None = None,
) -> Shape:
    """``links`` are (source, target) pairs; one given twice counts once. ``clear`` asks for links
    that run behind no item; without it a course has no points between its two items. ``aspect``:
    the room's width over its height; long layers wrap to match it.

    Refused with ``ValueError``: an item given twice, a link to an unknown item, and clear links
    without gaps to run through."""
    order = list(items)
    known = set(order)
    if len(known) < len(order):
        twice = next(n for i, n in enumerate(order) if n in order[:i])
        raise ValueError(f"{twice!r} is there twice: a flow holds an item once")
    pairs = list(dict.fromkeys(links))
    for link in pairs:
        for n in link:
            if n not in known:
                raise ValueError(f"{n!r} has a link but is not in the flow")
    if clear and min(layer_gap, item_gap) <= 0:
        raise ValueError("clear links need gaps above zero to run through")
    if not order:
        return Shape({}, (0.0, 0.0))

    corners = layered_layout(order, pairs, size, layer_gap, item_gap, part_gap, aspect=aspect)
    at = {n: Rect(*corners[n], *size(n)) for n in order}
    columns, place = _columns(at, _parts(order, pairs))
    ways = _ways(pairs, at, columns, place, item_gap, min(layer_gap, 2 * item_gap)) if clear else {}

    courses = [Course(a, "right", b, "left", ways.get((a, b), ())) for a, b in pairs]
    points = [p for c in courses for p in c.via]
    left = min([r.x for r in at.values()] + [x for x, _ in points])
    top = min([r.y for r in at.values()] + [y for _, y in points])
    right = max([r.x + r.width for r in at.values()] + [x for x, _ in points])
    foot = max([r.y + r.height for r in at.values()] + [y for _, y in points])

    ahead = [(a, b) for a, b in pairs if place[a].column < place[b].column]
    reached, leaving = {b for _, b in ahead}, {a for a, _ in ahead}
    starts = [n for n in order if n not in reached]
    ends = [n for n in order if n not in leaving]
    return Shape(
        items={n: Rect(r.x - left, r.y - top, r.width, r.height) for n, r in at.items()},
        size=(right - left, foot - top),
        head=starts[0] if len(starts) == 1 else "",
        joins=(
            *(Join(n, "left", "fixed side") for n in starts),
            *(Join(n, "right", "fixed side") for n in ends),
        ),
        courses=tuple(
            Course(c.source, c.leaves, c.target, c.enters, _moved(c.via, -left, -top))
            for c in courses
        ),
    )


def _moved(points: Iterable[Point], dx: float, dy: float) -> tuple[Point, ...]:
    return tuple((x + dx, y + dy) for x, y in points)


class _Column(NamedTuple):
    left: float
    right: float
    names: list[str]  # top to bottom


class _Place(NamedTuple):
    part: str
    column: int  # within its part, from the left


def _parts(order: Sequence[str], links: Iterable[Link]) -> dict[str, str]:
    """Each item's part, named after its first item."""
    near: dict[str, list[str]] = defaultdict(list)
    for a, b in links:
        near[a].append(b)
        near[b].append(a)
    part: dict[str, str] = {}
    for first in order:
        todo = [] if first in part else [first]
        while todo:
            n = todo.pop()
            if n not in part:
                part[n] = first
                todo += near[n]
    return part


def _columns(
    at: Mapping[str, Rect], part: Mapping[str, str]
) -> tuple[dict[str, list[_Column]], dict[str, _Place]]:
    """The columns of each part, left to right, and where each item stands in them."""
    shared: dict[tuple[str, float], list[str]] = defaultdict(list)
    for n, r in at.items():
        shared[part[n], r.x].append(n)
    columns: dict[str, list[_Column]] = defaultdict(list)
    place: dict[str, _Place] = {}
    for (p, x), names in sorted(shared.items(), key=lambda kv: kv[0][1]):
        for n in names:
            place[n] = _Place(p, len(columns[p]))
        names.sort(key=lambda n: at[n].y)
        columns[p].append(_Column(x, x + max(at[n].width for n in names), names))
    return columns, place


def _gaps(column: _Column, at: Mapping[str, Rect], item_gap: float) -> list[float]:
    """The middle of each gap in a column: above it, between its items, below it."""
    first, last = at[column.names[0]], at[column.names[-1]]
    between = [(at[a].y + at[a].height + at[b].y) / 2 for a, b in pairwise(column.names)]
    return [first.y - item_gap / 2, *between, last.y + last.height + item_gap / 2]


def _nearest(values: Sequence[float], wanted: float) -> int:
    i = bisect_left(values, wanted)
    if i == 0 or (i < len(values) and values[i] - wanted < wanted - values[i - 1]):
        return i
    return i - 1


def _ways(
    links: Sequence[Link],
    at: Mapping[str, Rect],
    columns: Mapping[str, list[_Column]],
    place: Mapping[str, _Place],
    item_gap: float,
    between: float,
) -> dict[Link, tuple[Point, ...]]:
    """The points each link passes. ``between`` is the least room between two columns."""

    def middle(n: str) -> float:
        return at[n].y + at[n].height / 2

    gaps = {p: [_gaps(c, at, item_gap) for c in cols] for p, cols in columns.items()}
    taken: dict[tuple[str, int, int], list[Link]] = defaultdict(list)  # who runs through a gap
    passes: dict[Link, list[tuple[int, int]]] = {}  # (column, gap) for each it passes
    for a, b in links:
        part, start = place[a]
        stop = place[b].column
        way = range(start + 1, stop) if stop > start else range(start, stop - 1, -1)
        y, end = middle(a), middle(b)
        passes[a, b] = []
        for done, i in enumerate(way):
            wanted = y + (end - y) / (len(way) - done + 1)
            gap = _nearest(gaps[part][i], wanted)
            y = gaps[part][i][gap]
            taken[part, i, gap].append((a, b))
            passes[a, b].append((i, gap))
    lane: dict[tuple[str, int, Link], float] = {}  # the height a link runs at through a column
    for (part, i, gap), here in taken.items():
        here.sort(key=lambda link: middle(link[0]) + middle(link[1]))  # fewer crossings beside it
        for k, link in enumerate(here, start=1):
            lane[part, i, link] = gaps[part][i][gap] + item_gap * (k / (len(here) + 1) - 0.5)

    out: dict[Link, tuple[Point, ...]] = {}
    for (a, b), passed in passes.items():
        part, start = place[a]
        cols, stop = columns[part], place[b].column
        ya, yb = middle(a), middle(b)
        points = [(cols[start].right, ya)]  # level past wider items in its own column
        levels = [(i, lane[part, i, (a, b)]) for i, _ in passed]
        if stop > start:
            for i, y in levels:
                points += [(cols[i].left, y), (cols[i].right, y)]
        else:
            turn = between / 4
            points.append((cols[start].right + turn, (ya + levels[0][1]) / 2))
            for i, y in levels:
                points += [(cols[i].right, y), (cols[i].left, y)]
            points.append((cols[stop].left - turn, (levels[-1][1] + yb) / 2))
        points.append((cols[stop].left, yb))
        ends = {(at[a].x + at[a].width, ya), (at[b].x, yb)}
        out[a, b] = tuple(p for p in points if p not in ends)
    return out
