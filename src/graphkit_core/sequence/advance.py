"""How a walkthrough moves from step to step (no Qt; unit 1 of the live reviews, qt-graphkit D59).

The **advance** is the person's choice, not the script's, and can be changed partway:

- **step by step**: each step waits for Next;
- **continuous**: a step that only tells something goes on by itself when its words have been said,
  or have had time to be read.

Whatever it is, a step that asks something, waits for a press or for a verdict waits for the person,
and so does the last one. Another way to advance is another entry in ``ADVANCES`` and its answer in
``runs_on``.
"""

from __future__ import annotations

from dataclasses import dataclass

from graphkit_core.cues import READING
from graphkit_core.sequence.script import NEXT, ScriptStep

STEP_BY_STEP, CONTINUOUS = "step by step", "continuous"
BETWEEN = 1.2  # s of rest after a step's words
LEAST = 4.0  # s a text that nobody reads aloud stays at least


@dataclass(frozen=True)
class Advance:
    name: str
    title: str
    does: str


ADVANCES = {
    a.name: a
    for a in (
        Advance(STEP_BY_STEP, "Step by step", "Each step waits for Next"),
        Advance(CONTINUOUS, "Continuous", "Goes on by itself; Pause stops it"),
    )
}


def runs_on(advance: str, step: ScriptStep, last: bool) -> bool:
    """Whether ``step`` goes on by itself."""
    if step.question or step.until or last:
        return False
    return advance == CONTINUOUS and step.wait == NEXT


def other(advance: str) -> str:
    """The next way to advance after ``advance``, for a button that changes it."""
    names = list(ADVANCES)
    return names[(names.index(advance) + 1) % len(names)]


def reading_time(step: ScriptStep, pace: float = 1.0) -> float:
    """Seconds to read a step that nobody reads aloud; its cues come within them."""
    said = len(step.spoken) + len(step.spoken_more) if step.cues else 0
    return max(max(len(step.text), said) / (READING * pace), LEAST)


__all__ = [
    "ADVANCES",
    "CONTINUOUS",
    "STEP_BY_STEP",
    "Advance",
    "other",
    "reading_time",
    "runs_on",
]
