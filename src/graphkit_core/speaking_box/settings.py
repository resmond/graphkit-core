"""Every spread of the speaking box and of what a step refers to (no Qt; units 6 and 7): what a
person can choose about them. The rule modules declare none: they take the value as an argument.

A host gives them to ``options.Choices`` and keeps the picks. A guide script offers them by name
at a step (``options = ["pace"]``).
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.options.rounds import Spread
from graphkit_core.speaking_box.forms import BOTH, ONLY_BARS, ONLY_FACE
from graphkit_core.speaking_box.lines import (
    ARROW,
    BALL,
    BEST,
    BRACKET,
    CORNERS,
    FITS,
    HALF,
    MIDDLES,
    WHOLE,
)
from graphkit_core.speaking_box.travel import AHEAD, FADE, GLIDE, PACES, SMALL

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
END = Spread(
    "end",
    "Where the line ends",
    ((BRACKET, "Bracket"), (ARROW, "Arrow"), (BALL, "Ball"), (FITS, "As it fits")),
    BRACKET,
)
# where the line leaves the box (D108): at one of eight places, or only at some of them
START = Spread(
    "start",
    "Where the line leaves the box",
    (
        (BEST, "Where it is cleanest"),
        (CORNERS, "At a corner only"),
        (MIDDLES, "At the middle of a side only"),
    ),
    BEST,
)
SPAN = Spread(
    "bracket",
    "A bracket above or below",
    ((WHOLE, "The whole width"), (HALF, "Half the width")),
    WHOLE,
)


def _inches(name: str, title: str, first: str, some: Sequence[float]) -> Spread:
    return Spread(name, title, tuple((f"{n:g}", f"{n:g} inch") for n in some), first, ladder=True)


ACROSS = _inches("across", "How far to the side", "1.5", (0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3))
DOWN = _inches("down", "How far above or below", "0.75", (0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5))
SIZE = Spread(
    "small-size",
    "The small form's size",
    tuple(
        (f"{n:g}", "As it was" if n == 1 else f"{n:g} ×")
        for n in (0.6, 0.7, 0.8, 0.9, 1, 1.15, 1.3, 1.5, 1.75)
    ),
    "1",
    ladder=True,
)
SHOWS = Spread(
    "small-shows",
    "What the small form shows",
    ((BOTH, "Face and bars"), (ONLY_FACE, "Face only"), (ONLY_BARS, "Bars only")),
    BOTH,
)

__all__ = ["ACROSS", "DOWN", "END", "PACE", "SHOWS", "SIZE", "SPAN", "START", "WAY"]
