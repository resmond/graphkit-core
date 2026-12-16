"""Framing: the rules that choose the next **frame** (the rectangle and zoom the view goes to).

Pictured as a magnifying glass over a stamp: after each change the view moves to show what
matters now, readably, and no more than it must. In order:

1. **should**: the cursor, its phantoms (each with room to grow when pointed at) and the other rich
   cards. If it fits at the zoom now (and that zoom is not past the ceiling), only pan.
2. Else zoom to fit *should*, if that stays at or above the floor (readable).
3. Else **must**: the cursor and its phantoms alone, if they fit at or above the floor.
4. Else the cursor alone: keep the zoom now if the cursor fits at it (never below the floor), the
   rest a scroll away.

Never zoom in past the ceiling. ``whole`` frames everything instead (the overview choice). The
glide to the frame is the drawing's work (qt-graphkit). Decision D62 in qt-graphkit's
decisions.md; first tried in the authoring-meld draft.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

FLOOR = 0.55  # the default zoom floor
CEILING = 1.1
MARGIN = 40.0  # scene units around a frame
PHANTOM_GROWTH = 0.2  # room around each phantom, as a share of its size, to grow when pointed at
WHOLE_FLOOR = 0.05


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def centre(self) -> tuple[float, float]:
        return (self.x + self.width / 2, self.y + self.height / 2)

    def united(self, other: Rect) -> Rect:
        x0, y0 = min(self.x, other.x), min(self.y, other.y)
        x1 = max(self.x + self.width, other.x + other.width)
        y1 = max(self.y + self.height, other.y + other.height)
        return Rect(x0, y0, x1 - x0, y1 - y0)

    def grown(self, dx: float, dy: float | None = None) -> Rect:
        dy = dx if dy is None else dy
        return Rect(self.x - dx, self.y - dy, self.width + 2 * dx, self.height + 2 * dy)


@dataclass(frozen=True)
class Frame:
    centre: tuple[float, float]
    zoom: float
    held: str  # what it holds: "should", "must", "cursor" or "whole"
    panned_only: bool = False


def reading_floor(text_pt: float, min_pt: float = 9.0) -> float:
    """The zoom at which text drawn at ``text_pt`` reads at ``min_pt`` on screen."""
    return min_pt / text_pt


def _fit(r: Rect, view: tuple[float, float]) -> float:
    return min(view[0] / max(r.width, 1.0), view[1] / max(r.height, 1.0))


def _union(rects: Iterable[Rect]) -> Rect | None:
    out = None
    for r in rects:
        out = r if out is None else out.united(r)
    return out


def frame(
    view: tuple[float, float],
    zoom_now: float,
    cursor: Rect,
    phantoms: Iterable[Rect] = (),
    other_rich: Iterable[Rect] = (),
    *,
    whole: Rect | None = None,
    floor: float = FLOOR,
    ceiling: float = CEILING,
    margin: float = MARGIN,
) -> Frame:
    """The next frame for a view of ``view`` = (width, height) pixels, now at ``zoom_now``."""
    if whole is not None:
        r = whole.grown(margin)
        return Frame(r.centre, max(min(_fit(r, view), ceiling), WHOLE_FLOOR), "whole")
    grown = [p.grown(PHANTOM_GROWTH * p.width, PHANTOM_GROWTH * p.height) for p in phantoms]
    core = _union([cursor, *grown]) or cursor
    must = core.grown(margin)
    should = (_union([core, *other_rich]) or core).grown(margin)
    if _fit(should, view) >= zoom_now and zoom_now <= ceiling:
        return Frame(should.centre, zoom_now, "should", panned_only=True)
    if _fit(should, view) >= floor:
        return Frame(should.centre, min(_fit(should, view), ceiling), "should")
    if _fit(must, view) >= floor:
        return Frame(must.centre, min(_fit(must, view), ceiling), "must")
    mine = cursor.grown(margin)
    return Frame(mine.centre, min(max(zoom_now, floor), _fit(mine, view), ceiling), "cursor")
