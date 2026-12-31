"""For whom a guide script is told, and at which pass (no Qt; after the live reviews, 2026-12-31).

Two things that whoever writes a script has to know. They are labelled here before there is a rule
for either: a rule cannot be written for what has no name.

- **The level** of the person (``LEVELS``):

  - ``pleb``: an absolute new user, who may be giving themselves a demonstration;
  - ``able-seaman``: uses the platform, and meets a basic function for the first time;
  - ``journeyman``: has seen everything in its basic form, and still comes across new details;
  - ``shipwright``: builds and reviews the platform itself.

  A script says for whom it was written (``level`` in its file), and whoever runs it says who is
  there (``Telling.level``). Nothing follows from either yet. They are words for writers: a person
  is not shown the name of their level.

- **The pass** (``PASSES``). It is not about the person but about the work that the script is a
  part of: the context above the script says whether this is the ``first`` trip through it or a
  ``repeat``. What explains what is shown and what is asked belongs to the first pass, and is
  marked so where it is written:

      spoken = "A row. <first>An arrow would run into its words.</first> So I use a bracket."

  On a repeat that part is left out (``told``), and the person can ask to have the step explained
  again, which says it in all its words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PLEB, ABLE_SEAMAN, JOURNEYMAN, SHIPWRIGHT = LEVELS = (
    "pleb",
    "able-seaman",
    "journeyman",
    "shipwright",
)
FIRST, REPEAT = PASSES = ("first", "repeat")
OPEN, CLOSE = "<first>", "</first>"
EXPLAIN = "Explain again"  # what the person presses for a step that left something out
_PART = re.compile(rf"([ \t]*){OPEN}(.*?){CLOSE}([ \t]*)", re.S)
_CLOSES = ".,;:!?)"  # no space stands before these


class TellingError(ValueError):
    """What is wrong with a level, a pass or a marked part, in words for a person."""


@dataclass(frozen=True)
class Telling:
    """What the context above a script says of this trip through it."""

    level: str = ""  # who is there ("": not said)
    pass_: str = FIRST

    def __post_init__(self) -> None:
        check_level(self.level)
        if self.pass_ not in PASSES:
            raise TellingError(f"a pass is one of {', '.join(PASSES)}, not {self.pass_!r}")

    @property
    def first(self) -> bool:
        return self.pass_ == FIRST


def check_level(level: str) -> str:
    """``level`` if it is one, or not said."""
    if level and level not in LEVELS:
        raise TellingError(f"a level is one of {', '.join(LEVELS)}, not {level!r}")
    return level


def marked(text: str) -> bool:
    """Whether a part of it is for the first pass only."""
    return OPEN in text or CLOSE in text


def check(text: str) -> None:
    """The marks are in pairs, one after the other, and each holds something."""
    rest = _PART.sub(" ", text)
    if OPEN in rest or CLOSE in rest:
        raise TellingError(f"{OPEN} and {CLOSE} go in pairs, and not one inside another")
    for part in _PART.finditer(text):
        if OPEN in part[2]:
            raise TellingError(f"{OPEN} and {CLOSE} go in pairs, and not one inside another")
        if not part[2].strip():
            raise TellingError(f"nothing stands between {OPEN} and {CLOSE}")


def told(text: str, pass_: str = FIRST) -> str:
    """``text`` as it is told at this pass: on the first with all its words and without the marks,
    on a repeat without what is marked for the first pass only."""
    check(text)
    if pass_ == FIRST:
        return text.replace(OPEN, "").replace(CLOSE, "")

    text = re.sub(
        rf"{CLOSE}([ \t]*){OPEN}", r"\1", text
    )  # two parts that follow each other are one

    def gap(part: re.Match[str]) -> str:
        before, after = text[: part.start()], text[part.end() :]
        at_an_end = not before.strip(" \t") or before.endswith("\n") or not after.strip(" \t")
        if at_an_end or after.startswith("\n") or after[:1] in _CLOSES:
            return ""
        return " " if part[1] or part[3] else ""

    out = _PART.sub(gap, text)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


__all__ = [
    "ABLE_SEAMAN",
    "CLOSE",
    "EXPLAIN",
    "FIRST",
    "JOURNEYMAN",
    "LEVELS",
    "OPEN",
    "PASSES",
    "PLEB",
    "REPEAT",
    "SHIPWRIGHT",
    "Telling",
    "TellingError",
    "check",
    "check_level",
    "marked",
    "told",
]
