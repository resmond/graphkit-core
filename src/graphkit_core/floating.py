"""One set of mouse moves for the windows and panels that float (no Qt; qt-graphkit D106).

============================  =====================================================
Drag with the left button     moves it, from free ground or its title
Ctrl + wheel                  scales it, by itself
Ctrl + right-click            opens its options
Alt + wheel                   how much shows through it
============================  =====================================================

They are the same everywhere, so that they are learned once. A left click with Ctrl is not among
them: in graphs and lists it picks one more. A host asks ``press`` and ``wheel`` what an event
means, and keeps a ``Floating`` for each window.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from graphkit_core.space import Rect

MOVE, SCALE, OPTIONS, CLEARER = "move", "scale", "options", "clearer"
LEFT, RIGHT = "left", "right"
SCALES = (0.6, 2.0)
SCALE_STEP = 0.1
CLEAREST = 0.9  # so much shows through at the most: one still finds it
CLEAR_STEP = 0.05
DRAGS = 4  # px: less is a click


def press(button: str, ctrl: bool = False, alt: bool = False, shift: bool = False) -> str:
    """What a button pressed on it means ("": nothing here)."""
    if alt or shift:
        return ""
    if button == LEFT and not ctrl:
        return MOVE
    return OPTIONS if button == RIGHT and ctrl else ""


def wheel(ctrl: bool = False, alt: bool = False, shift: bool = False) -> str:
    if shift or ctrl == alt:
        return ""
    return SCALE if ctrl else CLEARER


@dataclass(frozen=True)
class Floating:
    """``share``: where it is in the room that is left over, from the left and from the top, 0 to
    1; so it keeps its edge when the window gets another size. None: where it begins. ``clear``:
    how much shows through it, by what the host calls its states."""

    share: tuple[float, float] | None = None
    scale: float = 1.0
    clear: tuple[tuple[str, float], ...] = ()

    def at(self, room: Rect, size: tuple[int, int], begins: tuple[float, float]) -> Rect:
        """Where it is, whole in the room."""
        x, y = self.share or begins
        w, h = min(size[0], room.width), min(size[1], room.height)
        return Rect(
            room.x + round(x * (room.width - w)), room.y + round(y * (room.height - h)), w, h
        )

    def moved(self, room: Rect, to: Rect) -> Floating:
        def share(at: int, begins: int, left: int) -> float:
            return min(max((at - begins) / left, 0.0), 1.0) if left > 0 else 0.0

        return replace(
            self,
            share=(
                share(to.x, room.x, room.width - to.width),
                share(to.y, room.y, room.height - to.height),
            ),
        )

    def scaled(self, steps: int) -> Floating:
        much = min(max(self.scale + steps * SCALE_STEP, SCALES[0]), SCALES[1])
        return replace(self, scale=round(much, 2))

    def clear_in(self, state: str, begins: float) -> float:
        return dict(self.clear).get(state, begins)

    def clearer(self, state: str, begins: float, steps: int) -> Floating:
        """The wheel turned away from the person makes it firmer, as it makes other things larger:
        ``steps`` is above 0 then."""
        much = min(max(self.clear_in(state, begins) - steps * CLEAR_STEP, 0.0), CLEAREST)
        return replace(self, clear=tuple({**dict(self.clear), state: round(much, 2)}.items()))

    # ---- what a host keeps ---------------------------------------------------------------------
    def to_json(self) -> dict[str, object]:
        share = list(self.share) if self.share is not None else None
        return {"share": share, "scale": self.scale, "clear": dict(self.clear)}

    @classmethod
    def from_json(cls, kept: object) -> Floating:
        """What cannot be read is as at the beginning."""
        kept = kept if isinstance(kept, Mapping) else {}

        def number(v: object, low: float, high: float) -> bool:
            return isinstance(v, int | float) and not isinstance(v, bool) and low <= v <= high

        share, scale, clear = (kept.get(k) for k in ("share", "scale", "clear"))
        here = isinstance(share, list) and len(share) == 2 and all(number(v, 0, 1) for v in share)
        clear = clear if isinstance(clear, Mapping) else {}
        return cls(
            (float(share[0]), float(share[1])) if here else None,
            float(scale) if number(scale, *SCALES) else 1.0,
            tuple((str(k), float(v)) for k, v in clear.items() if number(v, 0, CLEAREST)),
        )


__all__ = [
    "CLEARER",
    "DRAGS",
    "LEFT",
    "MOVE",
    "OPTIONS",
    "RIGHT",
    "SCALE",
    "Floating",
    "press",
    "wheel",
]
