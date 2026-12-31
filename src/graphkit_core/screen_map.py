"""What is where in a window right now, as one picture (no Qt; unit 5 of the live reviews,
qt-graphkit D103).

A host measures its window and says what it found: **parts** (panels, buttons, words, nodes), each
with its place and with its **role** in what is being explained: the ``focus`` (what is spoken of),
in ``scope`` (it belongs to it and must stay in view), or neither. *What* is in focus and in scope
is decided by whoever explains, such as a guide script; *where* that is, is measured each time.

From the parts follow the **quiet zones** (``ScreenMap.quiet``): the largest rectangles in which
nothing stands. They overlap where free room has the shape of an L; of two that are nearly the same
only the better one is kept. A zone is worth more the larger it is, the nearer to the focus, and the
nearer to where the eye was last.

Anything that is put over a window should ask this map and not measure again: the speaking box
(``speaking_box``) and the layer that shows the zones do. A map is of one window. A program is not
always told where its windows stand on the screens, so nothing here goes from one window to
another.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from graphkit_core.space import Rect

# what a part is
PANEL, BUTTON, WORDS, NODE, IN_USE = ("panel", "button", "words", "node", "in use")
KEPT = "kept"  # free now, and wanted soon: where a panel opens (D107)
AREA = "area"  # around several things, as all the nodes of a graph: pointed at while it can be
KINDS = (PANEL, BUTTON, WORDS, NODE, IN_USE, KEPT, AREA)
FOCUS, SCOPE, REST = ROLES = ("focus", "scope", "")
CELL = 16  # px: how finely free room is looked for
FILLS = 0.5  # the same for an ``AREA``: beside a larger one there is no room
LARGE = 0.15  # of the window's room: a target this large is framed, not pointed at
ZONES = 6  # at most
ALIKE = 0.6  # two zones that share so much of the smaller one: only the better is kept
ENOUGH = 1 / 6  # of the room: a larger zone is not worth more
SIZE, NEAR, STEADY = 0.5, 0.35, 0.15  # what a zone's worth is made of
INCH = 96.0  # px, where the screen does not say
INCHES = (72.0, 200.0)  # what is believed of a screen that says


@dataclass(frozen=True)
class Part:
    at: Rect
    kind: str = WORDS
    role: str = REST
    name: str = ""


@dataclass(frozen=True)
class Zone:
    at: Rect
    worth: float  # 0 to 1


@dataclass(frozen=True)
class ScreenMap:
    """``room``: where something may be put. ``inch``: how many px of this screen are an inch."""

    room: Rect
    parts: tuple[Part, ...] = ()
    inch: float = INCH
    toward: Rect | None = None  # with no focus: what several equal targets lie in

    @property
    def focus(self) -> Rect | None:
        return next((p.at for p in self.parts if p.role == FOCUS), None)

    @property
    def scope(self) -> tuple[Rect, ...]:
        return tuple(p.at for p in self.parts if p.role == SCOPE)

    @property
    def large(self) -> bool:
        """The focus is so large that one frames it: an arrow at its edge would say nothing."""
        at = self.focus
        much = FILLS if self.around else LARGE
        return at is not None and area(at) >= much * area(self.room)

    @property
    def around(self) -> bool:
        return any(p.role == FOCUS and p.kind == AREA for p in self.parts)

    def taken(self) -> list[Rect]:
        """Where no zone is quiet. The ground of a large focus, and of a panel that holds the focus,
        is not taken: what stands on it is. Nor is that of the panel that several equal targets lie
        in. With a large panel in focus the others' empty ground is free too: what is said of it
        had better stand beside it."""
        focus = self.focus
        beside = self.large and not self.around
        return [
            p.at
            for p in self.parts
            if not (p.role == FOCUS and area(p.at) >= LARGE * area(self.room))
            and not (p.kind == PANEL and p.role == REST and focus and holds(p.at, focus))
            and not (p.kind == PANEL and p.role == REST and beside)
            and not (p.kind == PANEL and self.toward and holds(p.at, self.toward))
        ]

    def quiet(self, least: tuple[int, int] = (160, 90), last: Rect | None = None) -> list[Zone]:
        """The quiet zones of at least this size, the best first. ``last``: where the eye was."""
        room, focus = self.room, self.focus or self.toward
        across = (room.width**2 + room.height**2) ** 0.5 or 1.0

        def near(at: Rect, other: Rect | None) -> float:
            return 1.0 if other is None else 1.0 - min(apart(at, other) / across, 1.0)

        found = []
        for at in set(free_rects(room, self.taken(), least)):
            size = min(area(at) / (ENOUGH * area(room)), 1.0)
            worth = SIZE * size + NEAR * near(at, focus) + STEADY * near(at, last)
            found.append(Zone(at, round(worth, 3)))
        found.sort(key=lambda z: (-z.worth, -area(z.at), z.at.x, z.at.y))
        kept: list[Zone] = []
        for zone in found:
            if all(shared(zone.at, k.at) < ALIKE * min(area(zone.at), area(k.at)) for k in kept):
                kept.append(zone)
                if len(kept) == ZONES:
                    break
        return kept


def picture(
    room: Rect,
    parts: Sequence[Part],
    focus: Part | None = None,
    scope: Sequence[Rect] = (),
    inch: float = INCH,
    toward: Rect | None = None,
) -> ScreenMap:
    """The map of what a host measured. ``focus``: what is spoken of now; ``scope``: what belongs to
    it. The panel that holds the focus does too, unless it is large itself."""
    out = [] if focus is None else [Part(focus.at, focus.kind, FOCUS, focus.name)]
    for p in parts:
        if focus is not None and p.at == focus.at:
            continue
        around = p.kind == PANEL and focus is not None and holds(p.at, focus.at)
        small = area(p.at) < LARGE * area(room)
        out.append(Part(p.at, p.kind, SCOPE, p.name) if around and small else p)
    out += [Part(at, WORDS, SCOPE) for at in scope if focus is None or at != focus.at]
    return ScreenMap(room, tuple(out), inch, toward if focus is None else None)


def framed(whole: Rect, port: Rect) -> tuple[Rect, frozenset[str]] | None:
    """A frame around ``whole`` as far as the view ``port`` shows it, and the sides at which it goes
    on beyond the view: there the frame is open. None: nothing of it is in view."""
    left, top = max(whole.x, port.x), max(whole.y, port.y)
    right = min(whole.x + whole.width, port.x + port.width)
    bottom = min(whole.y + whole.height, port.y + port.height)
    if right <= left or bottom <= top:
        return None
    sides = {
        "left": whole.x < port.x,
        "top": whole.y < port.y,
        "right": whole.x + whole.width > port.x + port.width,
        "bottom": whole.y + whole.height > port.y + port.height,
    }
    return Rect(left, top, right - left, bottom - top), frozenset(
        s for s, on in sides.items() if on
    )


def around_all(rects: Sequence[Rect], margin: int = 0) -> Rect | None:
    """The smallest rectangle that holds them all, and so much more to each side."""
    if not rects:
        return None
    left, top = min(r.x for r in rects) - margin, min(r.y for r in rects) - margin
    right = max(r.x + r.width for r in rects) + margin
    bottom = max(r.y + r.height for r in rects) + margin
    return Rect(left, top, right - left, bottom - top)


def inch_of(said: float) -> float:
    """``said``: the px in an inch as the screen says it, which may be nonsense."""
    return said if INCHES[0] <= said <= INCHES[1] else INCH


def area(r: Rect) -> int:
    return max(r.width, 0) * max(r.height, 0)


def shared(a: Rect, b: Rect) -> int:
    wide = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    high = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    return wide * high if wide > 0 and high > 0 else 0


def passes(a: tuple[int, int], b: tuple[int, int], r: Rect) -> bool:
    """Whether the line from ``a`` to ``b`` runs over ``r``."""
    return any(
        r.x < a[0] + (b[0] - a[0]) * i / 40 < r.x + r.width
        and r.y < a[1] + (b[1] - a[1]) * i / 40 < r.y + r.height
        for i in range(1, 40)
    )


def holds(a: Rect, b: Rect) -> bool:
    return (
        a.x <= b.x
        and a.y <= b.y
        and a.x + a.width >= b.x + b.width
        and a.y + a.height >= b.y + b.height
    )


def apart(a: Rect, b: Rect) -> float:
    """How far the two are from each other, edge to edge (0: they touch or overlap)."""
    dx = max(a.x - b.x - b.width, b.x - a.x - a.width, 0)
    dy = max(a.y - b.y - b.height, b.y - a.y - a.height, 0)
    return (dx * dx + dy * dy) ** 0.5


def free_rects(room: Rect, taken: Sequence[Rect], least: tuple[int, int]) -> Iterator[Rect]:
    """Every free rectangle of ``room`` that cannot grow to any side, on a grid of ``CELL`` px."""
    cols, rows = room.width // CELL, room.height // CELL
    wide, high = (max(-(-n // CELL), 1) for n in least)
    if cols < wide or rows < high:
        return
    full = [bytearray(cols) for _ in range(rows + 1)]
    full[rows] = bytearray(b"\1" * cols)  # below the room nothing is free
    for r in taken:
        left, right = max((r.x - room.x) // CELL, 0), -((room.x - r.x - r.width) // CELL)
        top, bottom = max((r.y - room.y) // CELL, 0), -((room.y - r.y - r.height) // CELL)
        right, bottom = min(right, cols), min(bottom, rows)
        if left < right:
            for y in range(top, bottom):
                full[y][left:right] = b"\1" * (right - left)
    heights = [0] * cols
    for y in range(rows):
        row, below = full[y], full[y + 1]
        heights = [0 if row[x] else heights[x] + 1 for x in range(cols)]
        stack: list[tuple[int, int]] = []  # (where it begins, its height), rising
        for x in range(cols + 1):
            now, begins = heights[x] if x < cols else 0, x
            while stack and stack[-1][1] > now:
                begins, tall = stack.pop()
                # it cannot grow to the sides or up; down it cannot if something stands there
                if tall >= high and x - begins >= wide and any(below[begins:x]):
                    yield Rect(
                        room.x + begins * CELL,
                        room.y + (y + 1 - tall) * CELL,
                        (x - begins) * CELL,
                        tall * CELL,
                    )
            if now and (not stack or stack[-1][1] < now):
                stack.append((begins, now))


__all__ = [
    "AREA",
    "BUTTON",
    "FOCUS",
    "INCH",
    "IN_USE",
    "KEPT",
    "NODE",
    "PANEL",
    "REST",
    "SCOPE",
    "WORDS",
    "Part",
    "ScreenMap",
    "Zone",
    "apart",
    "area",
    "around_all",
    "framed",
    "holds",
    "inch_of",
    "passes",
    "picture",
    "shared",
]
