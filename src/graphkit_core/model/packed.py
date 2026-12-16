"""Packed tree layout: a query's variables as a tree, columns and rows sized to their own nodes.

Made for a query built one step at a time from a **cursor** (the variable the schema's offers come
from). Most nodes are **compact cards**; the one to three **rich cards** are large. A grid of equal
cells would push the rich cards far apart, so:

- each column (one per depth) is as wide as its widest node, each row as tall as its tallest;
- a child that leads to a rich card (is one, or has one below it) goes first among its siblings,
  so it shares its parent's row, and rich cards stand in a row as a clause reads;
- room can be kept beside the cursor for its **phantoms** (where new variables would stand): it is
  laid out as a last child of the cursor, under the key ``PHANTOM_ROOM``.

Children are placed right of their parent, one row per leaf, so nothing overlaps. Positions are
node centres, in scene units. Siblings keep the order given, apart from leads going first.
Decision D62 in qt-graphkit's decisions.md; first tried in the authoring-meld draft.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence

PHANTOM_ROOM = "__phantom_room__"

Size = tuple[float, float]


def packed_tree(
    root: str,
    children: Mapping[str, Sequence[str]],
    size: Callable[[str], Size],
    *,
    rich: Iterable[str] = (),
    cursor: str | None = None,
    phantom_room: Size | None = None,
    column_gap: float = 110.0,
    row_gap: float = 36.0,
) -> dict[str, tuple[float, float]]:
    """Centres for the tree under ``root``; ``children`` lists each node's children in order.

    ``size(node)`` gives a node's (width, height). With ``phantom_room`` and a ``cursor``, the room
    is placed as the cursor's last child and its centre returned under ``PHANTOM_ROOM``. A node
    reached twice (not a tree) raises ``ValueError``.
    """
    kids = {node: list(cs) for node, cs in children.items()}
    if phantom_room is not None and cursor is not None:
        kids.setdefault(cursor, []).append(PHANTOM_ROOM)

    parent: dict[str, str] = {}
    order = [root]  # every node reached, parents before children
    for node in order:
        for child in kids.get(node, ()):
            if child in parent or child == root:
                raise ValueError(f"{child!r} is reached twice: not a tree")
            parent[child] = node
            order.append(child)

    leads: set[str] = set()  # the rich cards and every node on the way to one
    for node in rich:
        if node != root and node not in parent:
            continue  # not in this tree
        while node not in leads:
            leads.add(node)
            if node == root:
                break
            node = parent[node]
    for cs in kids.values():
        cs.sort(key=lambda c: c not in leads)  # stable: otherwise the order given

    sizes = {n: (phantom_room if n == PHANTOM_ROOM else size(n)) for n in order}
    depth: dict[str, int] = {root: 0}
    row: dict[str, int] = {}
    next_row = 0
    stack = [root]
    while (
        stack
    ):  # depth first; a node's first child shares its row, each later child opens a new one
        node = stack.pop()
        if node != root:
            depth[node] = depth[parent[node]] + 1
        row[node] = next_row
        cs = kids.get(node, ())
        if not cs:
            next_row += 1
        stack.extend(reversed(cs))
    widths: dict[int, float] = {}
    heights: dict[int, float] = {}
    for node in order:
        w, h = sizes[node]
        widths[depth[node]] = max(widths.get(depth[node], 0.0), w)
        heights[row[node]] = max(heights.get(row[node], 0.0), h)
    xs = _centres(widths, column_gap)
    ys = _centres(heights, row_gap)
    return {node: (xs[depth[node]], ys[row[node]]) for node in order}


def _centres(extent: Mapping[int, float], gap: float) -> dict[int, float]:
    out, at = {}, 0.0
    for i in sorted(extent):
        out[i] = at + extent[i] / 2
        at += extent[i] + gap
    return out


def packed_placer(
    root: str,
    children: Mapping[str, Sequence[str]],
    *,
    rich: Iterable[str] = (),
    cursor: str | None = None,
    phantom_room: Size | None = None,
    column_gap: float = 110.0,
    row_gap: float = 36.0,
) -> Callable[[Callable[[str], Size]], tuple[dict[str, tuple[float, float]], tuple]]:
    """A placer for a view (qt-graphkit's ``ViewSync.placer``): given the drawn sizes, the
    top-left corner of each node of the tree, packed; no boxes. Nodes outside the tree are left
    to the view."""
    rich = tuple(rich)

    def place(size: Callable[[str], Size]) -> tuple[dict[str, tuple[float, float]], tuple]:
        def known(node: str) -> Size:
            try:
                return size(node)
            except KeyError:  # in the tree, not drawn: takes no room
                return (0.0, 0.0)

        centres = packed_tree(
            root,
            children,
            known,
            rich=rich,
            cursor=cursor,
            phantom_room=phantom_room,
            column_gap=column_gap,
            row_gap=row_gap,
        )
        out = {}
        for node, (x, y) in centres.items():
            w, h = phantom_room if node == PHANTOM_ROOM and phantom_room else known(node)
            out[node] = (x - w / 2, y - h / 2)
        return out, ()

    return place
