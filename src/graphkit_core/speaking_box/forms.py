"""The two forms of the speaking box (no Qt; units 6 and 3, qt-graphkit D103 to D105): full, or
shrunk to a face and a few bars that move with the voice.

Two things about the box vary apart from each other. Its **form** is the person's choice. Its
**content** follows from the script. It is shrunk only while a voice reads and there is nothing in
it to choose but to go on (``may_shrink``). What the small form shows is a person's setting
(``settings.SHOWS``), and its size is fixed (``SIZE``). ``Bars`` holds the last moments of the
voice's loudness.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence

FULL, SHRUNK = FORMS = ("full", "shrunk")
NEXT = "Next"
BARS, BAR_STEP = 5, 0.14  # how many bars, and the seconds that each stands for
BAR_FALLS = 0.35  # s from the loudest to nothing once the voice has ended
BOTH, ONLY_FACE, ONLY_BARS = SHOWN = ("both", "face", "bars")  # what the small form shows
# settled in the live reviews and fixed (2026-12-30): this was a pick, and is a constant now
SIZE = 1.0  # the small form's size, against the text beside it: as it was


def may_shrink(speaks: bool, choices: Sequence[str], reply: bool) -> bool:
    """Whether the box may be shown shrunk. ``speaks``: a voice reads its words."""
    return speaks and not reply and set(choices) <= {NEXT}


class Bars:
    """The last moments of the voice's loudness, the newest at the end. ``follow`` is told the time
    and may be called as often as one likes."""

    def __init__(self) -> None:
        self.levels: deque[float] = deque([0.0] * BARS, BARS)
        self._since: float | None = None

    def follow(self, loud: float | None, now: float) -> bool:
        """The voice is so loud now, 0 to 1 (None: it has ended). False: they are at rest."""
        if self._since is None or now - self._since > BARS * BAR_STEP:
            self._since = now - BAR_STEP
        while now - self._since >= BAR_STEP:
            self._since += BAR_STEP
            level = max(self.levels[-1] - BAR_STEP / BAR_FALLS, 0.0) if loud is None else loud
            self.levels.append(min(max(level, 0.0), 1.0))
        return any(self.levels)


__all__ = [
    "BARS",
    "BOTH",
    "FORMS",
    "FULL",
    "NEXT",
    "ONLY_BARS",
    "ONLY_FACE",
    "SHOWN",
    "SHRUNK",
    "SIZE",
    "Bars",
    "may_shrink",
]
