"""Sharing a window's room, as numbers (no Qt; qt-graphkit D90).

What a window worked out for itself, in pixels: how wide what is docked on one side stands so that
what is between sits in the middle, the share a side takes at the start, when the words in a bar
are shortened, and the size of a card that narrows beside another. Each is a function of numbers
the host measures; where things stand and who set that is the desk's and the engine's.
"""

from __future__ import annotations

from collections.abc import Callable

Size = tuple[int, int]
Box = tuple[int, int, int, int]
NOTHING_BESIDE = 5  # with nothing docked on the other side: one part in this many of the window


def balanced(beside: int, least: int, window: int) -> int:
    """How wide what is docked on one side stands so that what is between sits in the middle:
    as wide as what stands docked on the other side (``beside``; none: 0), and never narrower
    than its ``least``. With nothing on the other side it takes a fifth of the ``window``."""
    return max(beside if beside > 0 else window // NOTHING_BESIDE, least)


def evened(width: int, left: int, right: int) -> int:
    """``width``, corrected once by what is left over on each side of the middle (a handle's and
    a separator's widths differ): the room on the ``left`` and on the ``right`` come out equal."""
    return width + left - right


def first_share(share: float, have: int, need: int, most: float) -> float:
    """The share of the window a docked side takes at the start, so that the panel in it is as
    wide as what it holds needs (``need`` px, where it has ``have`` at ``share``): grown to that,
    to at most ``most``. A side that is wide enough keeps its share."""
    if have <= 0 or have >= need:
        return share
    return min(share * need / have, most)


def shortens(need: int, least: int, width: int) -> bool:
    """Whether the words in a bar are shortened: what stands in it in full (``need``) and the
    ``least`` of a message do not both fit its ``width``."""
    return need + least > width


def centred(room: Size, most: Size, margin: int) -> Box:
    """A box in the middle of ``room``: as large as ``most``, leaving ``margin`` on every side."""
    w = min(most[0], room[0] - 2 * margin)
    h = min(most[1], room[1] - 2 * margin)
    return (room[0] - w) // 2, (room[1] - h) // 2, w, h


def narrowed(
    wished: int,
    least: int,
    step: int,
    needed: Callable[[int], int],
    fits: Callable[[Size], bool],
) -> Size:
    """The size of a card that would be ``wished`` wide and stands beside others: narrowed by
    ``step`` until it ``fits`` or is at its ``least``. ``needed(width)``: the height it needs."""
    width = wished
    height = needed(width)
    while width > least and not fits((width, height)):
        width = max(least, width - step)
        height = needed(width)
    return width, height
