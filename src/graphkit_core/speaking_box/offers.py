"""Answers that a step offers to its question, at the speaking box (no Qt; after the live reviews
of 2026-12-31, where most answers were "yes" and typing it was more work than the question).

A step names them among its options (``options.entries``, the kind answer). They fold out of the
box with the question, **by themselves**: the one thing a step folds out, since an answer behind a
menu is more work than typing it. Settings stay behind the menu of the box.

- **Only where the box takes the answer itself** (``offered``): a host keeps answers, and no other
  window has the question.
- **One click keeps an answer,** as if it had been typed and kept with Enter, and the script goes
  on where the box offers that (``goes_on``): one click for every "yes".
- **A pencil stands beside the answers,** and the person turns it on to say more (after the live
  review of the first cut, where the script said which answer takes a comment). While it is on,
  the answer that is clicked is kept, the answer box is put in use, empty, and the step stays.
  What is typed and kept then is kept with the answer (``sequence.answers.together``); going on
  without typing leaves the answer alone. **It is off again at each question.**
- **The one that was chosen is marked**, also when the person comes back to the step.

The answer box stays under the question: what is typed there without an answer being clicked is
the whole answer.
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.options.entries import Entry
from graphkit_core.speaking_box.forms import NEXT

PENCIL = "\u270e"  # the button beside the answers: a comment goes with the one that is clicked
PENCIL_TIP = "Say more: the answer you click is kept, and you add a comment to it"
TITLE = "Your answer"  # above them, in what folds out
TIP = "Keep this answer"
TIP_GOES_ON = "Keep this answer and go on"
TIP_COMMENT = "Keep this answer, and say more in the answer box"


def offered(answers: Sequence[Entry], takes_notes: bool, elsewhere: bool) -> tuple[Entry, ...]:
    """Those that the box offers: all of them where it takes the answer itself, else none."""
    return tuple(answers) if takes_notes and not elsewhere else ()


def goes_on(comment: bool, choices: Sequence[str]) -> bool:
    """Whether a click on an answer goes on to the next step as well: no comment goes with it
    (the pencil is off), and the box offers the way to go on."""
    return not comment and NEXT in choices


def tip(comment: bool, choices: Sequence[str]) -> str:
    """What a click on an answer does now."""
    if comment:
        return TIP_COMMENT
    return TIP_GOES_ON if goes_on(comment, choices) else TIP


__all__ = [
    "PENCIL",
    "PENCIL_TIP",
    "TIP",
    "TIP_COMMENT",
    "TIP_GOES_ON",
    "TITLE",
    "goes_on",
    "offered",
    "tip",
]
