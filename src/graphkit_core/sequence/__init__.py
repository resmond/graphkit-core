"""Something that goes step by step, and where one is in it (no Qt; unit 1 of the live reviews,
guide scripts and their run; qt-graphkit D49).

- ``model``: what is drawn of it: a start, steps in order, lanes, an end (``Strip``), and where the
  steps stand on the line (``positions``).
- ``track``: the one cursor (``Cursor``), and what any sequence offers to a window that shows it and
  moves it (``Track``, ``Notes``).
- ``presenting``: what a presenter's window says beside the strip: the time, the words, the last
  press.
- ``script``, ``run``: a guide script from its file, and a guide that follows it, for a person or as
  a test. They are not imported here: they need the guide, and a sequence does not.

The first user outside this package is a review (``graphkit_core.review.track``).
"""

from graphkit_core.sequence.model import (
    AHEAD,
    CLOCK,
    DONE,
    FAILED,
    NOT_CHECKED,
    NOW,
    ORDER,
    PASSED,
    Mark,
    Strip,
    positions,
)
from graphkit_core.sequence.presenting import Presenting, screen_for
from graphkit_core.sequence.track import START, Cursor, Notes, Piece, Track

__all__ = [
    "AHEAD",
    "CLOCK",
    "DONE",
    "FAILED",
    "NOT_CHECKED",
    "NOW",
    "ORDER",
    "PASSED",
    "START",
    "Cursor",
    "Mark",
    "Notes",
    "Piece",
    "Presenting",
    "Strip",
    "Track",
    "positions",
    "screen_for",
]
