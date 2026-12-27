"""Where a card stands over a window, as numbers (no Qt; qt-graphkit D63, D72, D89).

Everything is a box ``(x, y, width, height)`` in the window's own coordinates; a place is the top
left corner of what is placed. One rule holds for all: **what is placed stays inside its room**, and
where it is larger than the room, its top left corner is what stays in view (``inside``).
"""

from __future__ import annotations

Box = tuple[int, int, int, int]
Point = tuple[int, int]
Size = tuple[int, int]
LABEL_GAP = 4  # px between a card's label and its open body beside it


def inside(at: tuple[float, float], size: Size, room: Box) -> Point:
    """``at``, moved as little as it takes to stand inside ``room``."""
    x, y, width, height = room
    return (
        round(max(min(at[0], x + width - size[0]), x)),
        round(max(min(at[1], y + height - size[1]), y)),
    )


def at_share(share: tuple[float, float], size: Size, room: Box) -> Point:
    """The place at a share of the room that is free for it: 0, 0 its top left corner, 1, 1 its
    bottom right. A small one's place is within a large one's."""
    x, y, width, height = room
    return (
        x + round(share[0] * max(width - size[0], 0)),
        y + round(share[1] * max(height - size[1], 0)),
    )


def share_at(at: Point, size: Size, room: Box) -> tuple[float, float]:
    """The share a place stands at (``at_share`` the other way round), inside the room."""
    x, y, width, height = room
    free = max(width - size[0], 1), max(height - size[1], 1)
    return (
        min(max((at[0] - x) / free[0], 0.0), 1.0),
        min(max((at[1] - y) / free[1], 0.0), 1.0),
    )


def over_label(label: Box, size: Size, room: Box, middle: Point) -> Point:
    """An open body over its label, from the label's corner nearest the window's: one at the left
    grows rightwards, one at the top downwards. ``middle``: the window's."""
    x, y, width, height = label
    left = x if x + (width - 1) // 2 < middle[0] else x + width - size[0]
    top = y if y + (height - 1) // 2 < middle[1] else y + height - size[1]
    return inside((left, top), size, room)


def off_label(home: Box, label: Box, room: Box, gap: int = LABEL_GAP) -> Point:
    """``home``, moved up or down off the label, so that a click there can rest the card; where
    there is room for neither, over it."""
    x, y, width, height = home
    if not overlap(home, label):
        return x, y
    above, below = label[1] - gap - height, label[1] + label[3] + gap
    if above >= room[1]:
        return x, above
    if below + height <= room[1] + room[3]:
        return x, below
    return x, y


def overlap(a: Box, b: Box) -> bool:
    """Whether two boxes share any of the window (an empty one covers nothing)."""
    return (
        min(a[2], a[3], b[2], b[3]) > 0
        and a[0] < b[0] + b[2]
        and b[0] < a[0] + a[2]
        and a[1] < b[1] + b[3]
        and b[1] < a[1] + a[3]
    )


class Largest:
    """The size of a body that changes as it is used: never smaller than it has been, so nothing
    jumps under the pointer, and never larger than the room. ``again`` starts over (its zoom, its
    level or the text's size changed)."""

    def __init__(self) -> None:
        self.size: Size = (0, 0)

    def again(self) -> None:
        self.size = (0, 0)

    def fit(self, wanted: Size, least: Size, room: Size) -> Size:
        self.size = (
            max(self.size[0], wanted[0], least[0]),
            max(self.size[1], wanted[1], least[1]),
        )
        return min(self.size[0], room[0]), min(self.size[1], room[1])
