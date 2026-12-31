"""How the speaking box goes from one place to the next (no Qt; unit 6, qt-graphkit D105): how long
it takes and in which way. The pace and the way are given: the pace is still asked in rounds, the
way is a person's setting (``settings``).

**A limited top speed.** What starts and stops gently peaks at three times its average, and that is
what the eye loses. Here it runs at one steady speed between a short start and a short stop
(``steady``), and that speed has a limit in inches a second (``Pace.fastest``), so it is the same on
every screen.

**The way** says what is seen meanwhile (``course``): the box glides; it is small on its way; or
it fades out here and in there.

**Its lines are calm on the way** (after the live reviews, 2026-12-31). A line that is drawn anew
from wherever the box is leaves it at another place, and ends in another way, several times on one
trip. So the lines of the step before go at once when the box sets out, only the target is lit
while it moves, and its line comes out to the target once it stands (``COMES_OUT``), as it will
stay. That holds in every way but ``small``, where the box opens on arrival and its line is there
with it. ``ahead`` ("line first") is kept as a name and goes as ``glide`` does: what made it differ
is what made the line restless.
"""

from __future__ import annotations

from dataclasses import dataclass

RAMP = 0.2  # of the time: to start, and again to stop
# of the time, at its end: the box stands, and its line comes out to the target. It was a quarter
# (a third of the time the box travels); after the live review of 2026-12-31 the line comes out
# one and a half times as fast, in two ninths of that time, and the box travels as long as it did
COMES_OUT = 2 / 11
FADES = 1.2  # times a short way: out and in, however far it is
SLOWEST = 2.5  # times the time of a short way, across the whole window
LEISURE = 3.2  # times a pointer's glide over a short way: what the paces are measured against
JUMPS = 24  # px: a correction of where it stands that is this small is not worth a glide


@dataclass(frozen=True)
class Pace:
    longer: float  # times the leisurely glide of before
    fastest: float  # inches a second


TIMES = (
    0.1,
    0.15,
    0.2,
    0.25,
    0.3,
    0.35,
    0.45,
    0.6,
    0.75,
    0.85,
    1.0,
    1.25,
    1.5,
    1.75,
    2.0,
    2.5,
    3.0,
    4.0,
)
AT_ONCE = 7.5  # inches a second at 1; twice as long is half as fast
PACES = {f"{t:g}": Pace(t, AT_ONCE / t) for t in TIMES}
GLIDE, SMALL, AHEAD, FADE = WAYS = ("glide", "small", "ahead", "fade")


@dataclass(frozen=True)
class Course:
    """``moved``: so much of the way is behind it; ``reach``: so far its line has got to the target
    (None: no line is seen); ``seen``: how clearly the box is."""

    moved: float
    reach: float | None = None
    seen: float = 1.0


def steady(share: float) -> float:
    """How much of the way after this share of the time."""
    top, s = 1 / (1 - RAMP), min(max(share, 0.0), 1.0)
    if s < RAMP:
        return top * s * s / (2 * RAMP)
    if s > 1 - RAMP:
        return 1 - top * (1 - s) ** 2 / (2 * RAMP)
    return top * (s - RAMP / 2)


def course(way: str, share: float) -> Course:
    if way == SMALL:
        return Course(steady(share))
    goes = 1 - COMES_OUT
    if share >= goes:  # it stands: its line comes out
        return Course(1.0, steady((share - goes) / COMES_OUT))
    share /= goes
    if way == FADE:
        return Course(0.0, seen=1 - 2 * share) if share < 0.5 else Course(1.0, seen=2 * share - 1)
    return Course(steady(share))


def glide_seconds(way: float, across: float, short: float) -> float:
    """How long it moves: ``short`` seconds for a short way, more for a long one, so that the eye
    can follow. ``across``: from corner to corner of the window."""
    return short * (1 + (SLOWEST - 1) * min(way / max(across, 1.0), 1.0))


def seconds(far: float, across: float, short: float, inch: float, pace: Pace, way: str) -> float:
    """``far``: the way in px; ``across``: from corner to corner of the window; ``short``: what a
    short way took before, in seconds; ``inch``: in px."""
    if way == FADE:
        return FADES * short * pace.longer / (1 - COMES_OUT)
    long = glide_seconds(far, across, short) * pace.longer
    long = max(long, far / (pace.fastest * inch * (1 - RAMP)))
    return long if way == SMALL else long / (1 - COMES_OUT)


__all__ = [
    "AHEAD",
    "FADE",
    "GLIDE",
    "JUMPS",
    "LEISURE",
    "PACES",
    "SMALL",
    "WAYS",
    "Course",
    "Pace",
    "course",
    "glide_seconds",
    "seconds",
    "steady",
]
