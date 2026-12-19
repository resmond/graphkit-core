"""One set of places for every arrangement (no Qt; qt-graphkit D70, from the stack-and-meld draft).

Each element stands over the mean of what it is derived from in the layers below it, so lines
between planes stay short in a stack, and a flat view opens with the places the stack had. The
lowest layer is ordered as the layer above reaches it. A row holds ``per_row`` boxes at most,
then folds. Places are box centres, y down, in a layer's own units.

A **meld** puts two layers in one flat view: *stacked* keeps the planes' order (the upper layer
above the lower one); *woven* puts each upper element just above what it is derived from, the
lower layer's rows opened to make room. A move made in any flat view carries back by the same
amount (``take_back``), so every arrangement keeps it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from graphkit_core.arrangement.layered import Layered

STACKED, WOVEN = "stacked", "woven"
STYLES = (STACKED, WOVEN)

Point = tuple[float, float]


@dataclass(frozen=True)
class Sizes:
    """The box every element is laid out with, the gaps between boxes, and the fold."""

    box_w: float = 216.0
    box_h: float = 62.0
    gap_x: float = 48.0
    gap_y: float = 30.0
    margin: float = 40.0
    per_row: int = 7

    @property
    def step_x(self) -> float:
        return self.box_w + self.gap_x

    @property
    def step_y(self) -> float:
        return self.box_h + self.gap_y


class Places:
    """The centres of every element, and the size of a plane that holds them all."""

    def __init__(self, layered: Layered, sizes: Sizes | None = None) -> None:
        self.layered = layered
        self.sizes = sizes or Sizes()
        self.centre: dict[str, Point] = {}
        self.wide = self.high = 0.0
        self.lay_out()

    # ---- the stack's places ------------------------------------------------------------------
    def lay_out(self) -> None:
        """Places every element afresh (moves taken back are lost)."""
        g, s = self.layered, self.sizes
        self.centre = {}
        want: dict[str, float | None] = {}
        bottom = g.ids(0)
        order: list[str] = []
        if len(g.layers) > 1:
            for i in sorted(g.ids(1)):
                order += [j for j in g.walk(i) if j in bottom and j not in order]
        order += [j for j in bottom if j not in order]
        for n, i in enumerate(order):
            want[i] = (n % s.per_row) * s.step_x
        self._rows(order, want)
        for k in range(1, len(g.layers)):
            here = g.ids(k)
            for i in here:
                links = g.derived_from(i)
                under = [self.centre[b][0] for b, _ in links if g.depth_of(b) < k]
                same = [b for b, _ in links if g.depth_of(b) == k]
                want[i] = sum(under) / len(under) if under else None
                if want[i] is None and same:  # over a neighbour of its own layer, once placed
                    want[i] = next((want[b] for b in same if want.get(b) is not None), None)
            first = min((x for i, x in want.items() if x is not None), default=0.0)
            for n, i in enumerate(sorted(here, key=lambda i: (want[i] is None, want[i] or 0, i))):
                if want[i] is None:
                    want[i] = first + n * s.step_x
            self._rows(sorted(here, key=lambda i: (want[i], i)), want)
        self._normalise()

    def _rows(self, order: list[str], want: Mapping[str, float | None]) -> None:
        """Boxes in rows: each as near its wanted x as the ones before it allow."""
        s = self.sizes
        for r in range(0, len(order), s.per_row):
            last: float | None = None
            for i in order[r : r + s.per_row]:
                x = float(want[i] or 0.0)
                if last is not None:
                    x = max(x, last + s.step_x)
                y = s.margin + s.box_h / 2 + (r // s.per_row) * s.step_y
                self.centre[i] = (x, y)
                last = x

    def _normalise(self) -> None:
        """The leftmost box a margin from the plane's left edge; the plane's size."""
        s = self.sizes
        if not self.centre:
            self.wide, self.high = 2 * s.margin, 2 * s.margin
            return
        xs = [x for x, _ in self.centre.values()]
        ys = [y for _, y in self.centre.values()]
        left = min(xs) - s.box_w / 2 - s.margin
        self.centre = {i: (x - left, y) for i, (x, y) in self.centre.items()}
        self.wide = max(xs) - min(xs) + s.box_w + 2 * s.margin
        self.high = max(ys) + s.box_h / 2 + s.margin

    # ---- flat views ------------------------------------------------------------------------
    def flat(self, depths: Iterable[int], style: str = STACKED) -> dict[str, Point]:
        """Places for a flat view of one layer, or of two melded: ``{id: (x, y)}``."""
        if style not in STYLES:
            raise ValueError(f"a meld is one of {', '.join(STYLES)}, not {style!r}")
        g, s = self.layered, self.sizes
        layers = sorted(set(depths))
        if len(layers) == 1:
            return {i: self.centre[i] for i in g.ids(layers[0])}
        if len(layers) != 2:
            raise ValueError("a flat view shows one layer, or two melded")
        low, up = layers
        place: dict[str, Point] = {}
        if style == STACKED:
            lift = max((self.centre[i][1] for i in g.ids(up)), default=0.0) + s.box_h + 2 * s.gap_y
            for i in g.ids(low):
                x, y = self.centre[i]
                place[i] = (x, y + lift)
            for i in g.ids(up):
                place[i] = self.centre[i]
            return place
        row_step = 2 * s.step_y  # woven: every row of the lower layer gets a row above it
        for i in g.ids(low):
            x, y = self.centre[i]
            row = round((y - s.margin - s.box_h / 2) / s.step_y)
            place[i] = (x, s.margin + s.box_h / 2 + row * row_step + s.step_y)
        taken: dict[float, list[float]] = {}
        for i in sorted(g.ids(up), key=lambda i: self.centre[i][0]):
            under = [place[b] for b, _ in g.derived_from(i) if b in place]
            if under:
                x = sum(p[0] for p in under) / len(under)
                y = min(p[1] for p in under) - s.step_y
            else:  # derived from nothing in the lower layer: a row of its own on top
                x, y = self.centre[i][0], s.margin + s.box_h / 2 - s.step_y
            row_xs = taken.setdefault(y, [])
            while any(abs(x - other) < s.step_x for other in row_xs):
                x += s.step_x
            row_xs.append(x)
            place[i] = (x, y)
        top = min(p[1] for p in place.values()) - s.box_h / 2 - s.margin
        return {i: (x, y - top) for i, (x, y) in place.items()}

    def take_back(
        self, depths: Iterable[int], placed: Mapping[str, Point], style: str = STACKED
    ) -> dict[str, Point]:
        """Places a person gave in a flat view, onto the stack: each element moves by as much as
        it was moved from the flat view's own place. The moves made, ``{id: (dx, dy)}``."""
        before = self.flat(list(depths), style)
        moved: dict[str, Point] = {}
        for i, (x, y) in placed.items():
            if i not in before:
                continue
            dx, dy = x - before[i][0], y - before[i][1]
            if dx or dy:
                cx, cy = self.centre[i]
                self.centre[i] = (cx + dx, cy + dy)
                moved[i] = (dx, dy)
        return moved
