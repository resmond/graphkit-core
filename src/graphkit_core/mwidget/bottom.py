"""Where the systemic controls stand: along the bottom of the window (no Qt; qt-graphkit D72).

Every control that stands over the window (a card's label and its open body, the message bubble)
is a **piece**. Pieces rest side by side on one **line** at the bottom, in three **zones** (left,
centre, right), and open upwards. The order is data (``Order``, a YAML file of the host's): each
zone lists its pieces as they are read, left to right. A control not listed places itself.

``arrange`` gives every piece its place:

- **resting** pieces stand on the line: the left zone from the left edge, the right zone from the
  right edge, the centre zone in the middle. Where a row is full, the next stands above it;
- **open** pieces stand above what rests under them. In the left and the centre zone one stands over
  its own label, as a menu does (the left zone: left edges in line). In the right zone it stands at
  the room's right edge, wherever its label is, to cover as little of the work as it can (D95). One
  that would cover another is set beside it, else above it;
- open pieces keep clear of what the host names (``keep``: buttons that stand over the work), where
  there is room for that;
- a piece may have a **room** of its own (the message bubble: the graph's view). The line is as
  high as the rooms that end near the window's bottom need, also while their piece is not shown,
  so nothing moves up and down as messages come and go. A room that ends far above the bottom (a
  panel is docked under it) has a line of its own.

Where there is no free place, a piece stands at its own, inside the room, over the others.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from graphkit_core.mwidget.spec import SpecError

LEFT, CENTRE, RIGHT = ZONES = ("left", "centre", "right")
GAP = 6  # px between two pieces
NEAR = 24  # px: a room ending this close to the window's bottom shares its line

Box = tuple[int, int, int, int]  # x, y, width, height


@dataclass(frozen=True)
class Order:
    """Which pieces stand in which zone, each zone read left to right."""

    left: tuple[str, ...] = ()
    centre: tuple[str, ...] = ()
    right: tuple[str, ...] = ()

    def zone(self, piece: str) -> str | None:
        return next((z for z in ZONES if piece in getattr(self, z)), None)

    @classmethod
    def read(cls, data: Mapping[str, Sequence[str] | None]) -> Order:
        """From a file's data; an unknown zone or a piece named twice is an error."""
        if not isinstance(data, Mapping):
            raise SpecError(f"the bottom order: a list of pieces for each of {', '.join(ZONES)}")
        strange = [str(k) for k in data if k not in ZONES]
        if strange:
            raise SpecError(f"the bottom order: no zone {', '.join(strange)}")
        zones = {}
        for zone, pieces in data.items():
            if isinstance(pieces, str) or not all(isinstance(p, str) for p in pieces or ()):
                raise SpecError(f"the bottom order, {zone}: a list of piece names")
            zones[zone] = tuple(pieces or ())
        named = [p for pieces in zones.values() for p in pieces]
        twice = sorted({p for p in named if named.count(p) > 1})
        if twice:
            raise SpecError(f"the bottom order: {', '.join(twice)} named twice")
        return cls(**zones)


def load_order(path: Path) -> Order:
    return Order.read(yaml.safe_load(path.read_text()) or {})


@dataclass(frozen=True)
class Piece:
    id: str
    width: int
    height: int
    open: bool = False  # an open body, else a label (or a message) at rest
    room: Box | None = None  # its own, else the window's
    lift: int = 0  # px kept free under it, in its room
    label: tuple[int, int] | None = None  # an open body's label that stands elsewhere: x, width
    shown: bool = True  # False: only its room counts

    @property
    def key(self) -> tuple[str, bool]:
        return self.id, self.open


def _bottom(box: Box) -> int:
    return box[1] + box[3]


def _clash(a: Box, b: Box) -> bool:
    """Whether two boxes are closer than the gap."""
    return (
        a[0] < b[0] + b[2] + GAP
        and b[0] < a[0] + a[2] + GAP
        and a[1] < b[1] + b[3] + GAP
        and b[1] < a[1] + a[3] + GAP
    )


def _inside(box: Box, room: Box) -> Box:
    """``box`` moved into ``room``; larger than it: from its top left corner."""
    x = max(room[0], min(box[0], room[0] + room[2] - box[2]))
    y = max(room[1], min(box[1], room[1] + room[3] - box[3]))
    return x, y, box[2], box[3]


def _free(home: Box, taken: Sequence[Box], room: Box) -> Box:
    """The free place nearest ``home``: as low as can be, then as little aside as can be."""
    x, y, w, h = home = _inside(home, room)
    xs = [x, *(t[0] - GAP - w for t in taken), *(t[0] + t[2] + GAP for t in taken)]
    ys = [y, *(t[1] - GAP - h for t in taken)]
    spots = [
        (a, b, w, h)
        for a in xs
        for b in ys
        if b <= y and (a, b, w, h) == _inside((a, b, w, h), room)
        if not any(_clash((a, b, w, h), t) for t in taken)
    ]
    return min(spots, key=lambda s: (y - s[1], abs(s[0] - x)), default=home)


def _down(box: Box, taken: Sequence[Box], room: Box) -> Box:
    """``box`` as low as it can stand where it is: set aside, less may rest under it."""
    x, y, w, h = box
    ys = [_bottom(room) - h, *(t[1] - GAP - h for t in taken)]
    free = [b for b in ys if b > y and not any(_clash((x, b, w, h), t) for t in taken)]
    return x, max(free, default=y), w, h


def line(room: Box, pieces: Iterable[Piece]) -> int:
    """The y on which the pieces rest: the window's bottom, or a little higher where the room of
    one of them ends near it."""
    ends = [_bottom(p.room) for p in pieces if p.room is not None]
    return min([_bottom(room), *(e for e in ends if 0 <= _bottom(room) - e <= NEAR)])


def arrange(
    order: Order, room: Box, pieces: Iterable[Piece], keep: Sequence[Box] = ()
) -> dict[tuple[str, bool], Box]:
    """Where each listed piece that is shown stands, by ``(id, open)``. ``room``: where controls
    may stand in the window, its margins taken off. ``keep``: what open pieces keep clear of."""
    pieces = [p for p in pieces if order.zone(p.id)]
    ground = line(room, pieces)
    out: dict[tuple[str, bool], Box] = {}

    def in_order(is_open: bool) -> list[tuple[str, Piece]]:
        """From the edges inwards; the centre zone last."""
        found = {p.id: p for p in pieces if p.shown and p.open == is_open}
        ids = [(LEFT, i) for i in order.left] + [(RIGHT, i) for i in reversed(order.right)]
        ids += [(CENTRE, i) for i in order.centre]
        return [(zone, found[i]) for zone, i in ids if i in found]

    def own_room(p: Piece) -> Box:
        """Its room, down to the line where that is near."""
        r = p.room or room
        end = min(_bottom(r), ground) if _bottom(r) - ground <= NEAR else _bottom(r)
        return r[0], r[1], r[2], max(end - p.lift - r[1], 0)

    resting = in_order(False)
    middle = [p.width for zone, p in resting if zone == CENTRE]
    next_x = room[0] + (room[2] - sum(middle) - GAP * max(len(middle) - 1, 0)) // 2
    for zone, p in resting:
        r = own_room(p)
        x = r[0] if zone == LEFT else r[0] + r[2] - p.width
        if zone == CENTRE:
            x, next_x = next_x, next_x + p.width + GAP
        home = (x, _bottom(r) - p.height, p.width, p.height)
        out[p.key] = _free(home, list(out.values()), r)

    rest = sorted(out.values(), key=_bottom, reverse=True)
    opened = in_order(True)

    def stand(some: Sequence[tuple[str, Piece]]) -> tuple[dict[tuple[str, bool], Box], bool]:
        """The open pieces' places, given in turn, and whether none covers another."""
        given = dict(out)
        clear = True
        for zone, p in some:
            clear = _stand(zone, p, given) and clear
        return given, clear

    def _stand(zone: str, p: Piece, out: dict[tuple[str, bool], Box]) -> bool:
        r = own_room(p)
        mine = out.get((p.id, False))
        at = p.label or (mine and (mine[0], mine[2]))
        if zone == CENTRE:
            middle_x = at[0] + at[1] // 2 if at else r[0] + r[2] // 2
            x = middle_x - p.width // 2
        elif zone == LEFT:
            x = at[0] if at else r[0]
        else:
            x = r[0] + r[2] - p.width
        home = _inside((x, _bottom(r) - p.height, p.width, p.height), r)
        for t in rest:  # above what rests under it
            if _clash(home, t):
                home = (home[0], t[1] - GAP - p.height, p.width, p.height)
        taken = list(out.values())
        for blocks in ([*taken, *keep], taken):  # no room clear of what is kept: over it
            found = _down(_free(home, blocks, r), blocks, r)
            if not any(_clash(found, b) for b in blocks):
                break
        out[p.key] = found
        return not any(_clash(found, t) for t in taken)

    first, clear = stand(opened)
    if clear:
        return first
    for one in opened:  # no room beside the others: let one stand first, and they give way
        given, clear = stand([one, *(o for o in opened if o is not one)])
        if clear:
            return given
    return first
