"""How the speaking box goes from one place to the next (no Qt; qt-graphkit D105): how long it takes
and in which way. Both are the person's choice (``options``).

**A limited top speed.** What starts and stops gently peaks at three times its average, and that is
what the eye loses. Here it runs at one steady speed between a short start and a short stop
(``steady``), and that speed has a limit in inches a second (``Pace.fastest``), so it is the same on
every screen.

**The way** says what is seen meanwhile (``course``): the box glides; it is small on its way; its
line goes ahead to the target and the box follows; or it fades out here and in there.
"""

from __future__ import annotations

from dataclasses import dataclass

from graphkit_core.avatar import glide_seconds
from graphkit_core.options import Spread

RAMP = 0.2  # of the time: to start, and again to stop
REACHES = 0.35  # of the time: the line goes ahead
FADES = 1.2  # times a short way: out and in, however far it is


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
GLIDE, SMALL, AHEAD, FADE = "glide", "small", "ahead", "fade"
PACE = Spread(
    "pace",
    "How long it takes (less is quicker)",
    tuple((key, f"{key} × the time") for key in PACES),
    "0.45",
    ladder=True,
)
WAY = Spread(
    "way",
    "How it moves",
    (
        (GLIDE, "Glides"),
        (SMALL, "Small on its way"),
        (AHEAD, "Line first"),
        (FADE, "Fades out and in"),
    ),
    AHEAD,
)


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
    if way == AHEAD:
        if share < REACHES:
            return Course(0.0, steady(share / REACHES))
        return Course(steady((share - REACHES) / (1 - REACHES)), 1.0)
    if way == FADE:
        return Course(0.0, seen=1 - 2 * share) if share < 0.5 else Course(1.0, seen=2 * share - 1)
    return Course(steady(share))


def seconds(far: float, across: float, short: float, inch: float, pace: Pace, way: str) -> float:
    """``far``: the way in px; ``across``: from corner to corner of the window; ``short``: what a
    short way took before, in seconds; ``inch``: in px."""
    if way == FADE:
        return FADES * short * pace.longer
    long = glide_seconds(far, across, short) * pace.longer
    long = max(long, far / (pace.fastest * inch * (1 - RAMP)))
    return long / (1 - REACHES) if way == AHEAD else long


__all__ = ["PACE", "PACES", "WAY", "Course", "Pace", "course", "seconds", "steady"]
