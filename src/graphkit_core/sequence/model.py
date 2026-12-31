"""What is drawn of a sequence (no Qt; unit 1 of the live reviews, qt-graphkit D49).

A ``Strip`` is a picture in words: a start, steps, an end, and which step is the present one. It is
made anew each time something changed, and holds no rule.

The line's **axis** says what distance means. ``ORDER``: nothing but before and after, so the steps
stand evenly. ``CLOCK``: time, so every step needs its ``at`` and stands where that falls. A
sequence without times can never be drawn as if it had them.

Across the line are **lanes**: who acts. One lane or none needs no name.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

ORDER, CLOCK = "order", "clock"
DONE, NOW, AHEAD = "done", "now", "ahead"
PASSED, FAILED, NOT_CHECKED = "passed", "failed", "not checked"


@dataclass(frozen=True)
class Mark:
    """One step on the line. ``state``: done (it happened, wherever the cursor is), now or ahead."""

    key: str
    title: str
    state: str = AHEAD
    lane: str = ""
    is_key: bool = False  # worth finding again at a glance
    result: str = ""  # of a test: passed, failed or not checked
    tip: str = ""
    at: float | None = None  # seconds from the start, on a clock axis
    waits: bool = False  # it is done by the person in the main window


@dataclass(frozen=True)
class Strip:
    title: str
    marks: tuple[Mark, ...]
    at: str = ""  # the key of the present step ("": at the start)
    start: str = "Start"
    end: str = "End"
    ended: str = ""  # how it ended, once it has
    reached: bool = False  # what it is for has happened, though one may still go through it
    about: str = ""  # a word on this way through it
    lanes: tuple[tuple[str, str], ...] = ()  # (lane, its name), from the top
    axis: str = ORDER
    can_previous: bool = False
    can_next: bool = False
    next_says: str = "Next"

    @property
    def number(self) -> int:
        """Which step the present one is, from 1; 0 at the start."""
        return next((n for n, m in enumerate(self.marks, 1) if m.key == self.at), 0)

    @property
    def says(self) -> str:
        """Where one is, in a line."""
        if self.ended:
            checked = [m.result for m in self.marks if m.result]
            counts = [f"{checked.count(r)} {r}" for r in (PASSED, FAILED, NOT_CHECKED)]
            some = ", ".join(c for c in counts if not c.startswith("0 "))
            return f"{self.ended}: {some}" if some else self.ended
        if not self.number:
            return f"{self.start}, {len(self.marks)} steps ahead"
        return f"Step {self.number} of {len(self.marks)}"


def positions(strip: Strip) -> tuple[float, ...]:
    """Where each step stands between the start (0) and the end (1)."""
    if strip.axis == ORDER:
        return tuple(n / (len(strip.marks) + 1) for n in range(1, len(strip.marks) + 1))
    if strip.axis != CLOCK:
        raise ValueError(f"an axis is {ORDER!r} or {CLOCK!r}, not {strip.axis!r}")
    times = [m.at for m in strip.marks]
    if any(t is None or t < 0 for t in times) or times != sorted(times):
        raise ValueError("on a clock axis every step has its time, and no step is before the last")
    whole = max(times, default=0.0) or 1.0
    return tuple(t / whole for t in times)


def lanes_of(strip: Strip) -> Sequence[tuple[str, str]]:
    """The lanes worth drawing: from two on."""
    used = {m.lane for m in strip.marks}
    some = [lane for lane in strip.lanes if lane[0] in used]
    return some if len(some) > 1 else ()
