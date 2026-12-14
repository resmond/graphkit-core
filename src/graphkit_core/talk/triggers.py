"""Words that do something when they are said by themselves (qt-graphkit D52, no Qt).

A trigger counts only as a whole **stretch**, between two pauses, and nothing else in it: "Go." is
one, "Go back to the evidence" is none. Capitals and punctuation do not matter. After a short pause
the recogniser may put the word into the stretch before it, as a sentence of its own ("Tell me about
Part. Go."): that counts too, but a comma before it, or nothing, does not. ``KINDS`` is the
table: what each does, its phrase at first, and that it is off until the person turns it on. The one
without a phrase (``ANSWER``) is for the words of the callout on the screen, which
``graphkit_core.spoken_answers`` knows (D54). No tool changes one. A verdict is never given by one.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

SEND, ANSWER = "send", "answer"
LONGEST, MOST_WORDS = 30, 3
_LAST = re.compile(
    r"(.*[^\s.][.!?][\"')\]”’»]*)\s+([^.!?]+)[.!?…\s]*", re.S
)  # "..." ends no sentence


def bare(text: str) -> str:
    """``text`` as it is compared."""
    return " ".join("".join(c if c.isalnum() else " " for c in text.casefold()).split())


@dataclass(frozen=True)
class Trigger:
    name: str
    does: str
    phrase: str = ""  # none: what counts depends on what is on the screen
    on: bool = False


KINDS = (
    Trigger(SEND, "Sends the line, as Go does", "go"),
    Trigger(ANSWER, "Answers the callout on the screen, as its button does"),
)


class Triggers:
    def __init__(self) -> None:
        self._all = {t.name: t for t in KINDS}

    def __getitem__(self, name: str) -> Trigger:
        return self._all[name]

    def match(self, stretch: str) -> str:
        """The name of the trigger that a whole stretch is, if it is on."""
        said = bare(stretch)
        mine = (t.name for t in self._all.values() if t.on and t.phrase and bare(t.phrase) == said)
        return next(mine, "")

    def ending(self, stretch: str) -> tuple[str, str, str]:
        """The trigger that is the last sentence of a finished stretch, what was said before it and
        the words of the trigger; empty if there is none."""
        if found := _LAST.fullmatch(stretch):
            before, last = found.groups()
            if name := self.match(last):
                return name, before.strip(), last
        return "", "", ""

    def set(self, name: str, on: bool | None = None, phrase: str | None = None) -> bool:
        """Whether the phrase will do; if not, nothing changes."""
        now = self._all[name]
        if not now.phrase:
            if phrase is None:
                self._all[name] = replace(now, on=now.on if on is None else bool(on))
            return phrase is None
        phrase = now.phrase if phrase is None else " ".join(phrase.split())
        if not 1 <= len(bare(phrase).split()) <= MOST_WORDS or len(phrase) > LONGEST:
            return False
        self._all[name] = replace(now, on=now.on if on is None else bool(on), phrase=phrase)
        return True

    def remembered(self) -> dict[str, Any]:
        return {
            t.name: {"on": t.on} | ({"phrase": t.phrase} if t.phrase else {})
            for t in self._all.values()
        }

    def restore(self, kept: Any) -> None:
        """What is not usable is left as it is."""
        for name in self._all:
            one = kept.get(name) if isinstance(kept, Mapping) else None
            if isinstance(one, Mapping):
                phrase = one.get("phrase") if self._all[name].phrase else None
                self.set(name, one.get("on") is True, phrase if isinstance(phrase, str) else None)
