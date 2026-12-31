"""Answers that a step offers to its question, at the speaking box (no Qt; after the live reviews
of 2026-12-31, where most answers were "yes" and typing it was more work than the question).

A step names them among its options (``options.entries``, the kind answer). They fold out of the
box with the question, **by themselves**: the one thing a step folds out, since an answer behind a
menu is more work than typing it. Settings stay behind the menu of the box.

- **Only where the box takes the answer itself** (``offered``): a host keeps answers, and no other
  window has the question.
- **A plain one:** one click keeps what it says, as if it had been typed and kept with Enter, and
  the script goes on where the box offers that (``goes_on``): one click for every "yes".
- **One with room for a comment** shows a pencil after its words (``words``). The click keeps it
  and puts the answer box in use, empty. What is typed and kept then is kept with it
  (``sequence.answers.together``); going on without typing leaves the choice alone.
- **The one that was chosen is marked**, also when the person comes back to the step.

The answer box stays under the question, for an answer that fits none of them.
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.options.entries import Entry
from graphkit_core.speaking_box.forms import NEXT

PENCIL = "\u270e"  # after the words of one that takes a comment
TITLE = "Your answer"  # above them, in what folds out
TIP = "Keep this answer"
TIP_GOES_ON = "Keep this answer and go on"
TIP_COMMENT = "Keep this answer, and say more in the answer box"


def words(entry: Entry) -> str:
    """What stands on it."""
    return f"{entry.says} {PENCIL}" if entry.comment else entry.says


def offered(answers: Sequence[Entry], takes_notes: bool, elsewhere: bool) -> tuple[Entry, ...]:
    """Those that the box offers: all of them where it takes the answer itself, else none."""
    return tuple(answers) if takes_notes and not elsewhere else ()


def goes_on(entry: Entry, choices: Sequence[str]) -> bool:
    """Whether a click on it goes on to the next step as well: it is a plain one, and the box
    offers the way to go on."""
    return not entry.comment and NEXT in choices


def tip(entry: Entry, choices: Sequence[str]) -> str:
    if entry.comment:
        return TIP_COMMENT
    return TIP_GOES_ON if goes_on(entry, choices) else TIP


__all__ = [
    "PENCIL",
    "TIP",
    "TIP_COMMENT",
    "TIP_GOES_ON",
    "TITLE",
    "goes_on",
    "offered",
    "tip",
    "words",
]
