"""One door for what is asked of a component (D89, pattern 3): a person's click, a script and an
agent ask in the same way, each saying who it is ``by``.

An ``Ask`` is a verb, the component, what it is asked to be, and who asks. The ``Door`` keeps every
value asked for with who set it (``values``) and says whether a change may be made: ``ask`` gives
None when it may, else a ``Said`` with the reason. Nothing is moved then; the host says it in one
quiet line (``line``) and offers to allow it, which is the same ask by the person's hand.

Saying again what is so is always let through, and leaves whoever set it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from graphkit_core.components import words as W
from graphkit_core.components.engine import Said, Verb
from graphkit_core.components.values import Values, left_by, refusal

ASKERS = {W.AGENT: "An assistant", W.SCRIPT: "A script", W.RULE: "The window"}


@dataclass(frozen=True)
class Ask:
    verb: str  # one that sets a term (``words.SETS``)
    target: str
    to: Any = ""
    by: str = W.HAND
    until: str = W.ASKED_AGAIN  # what lets go of it, when the person asks

    def __post_init__(self) -> None:
        if self.verb not in W.SETS:
            raise ValueError(f"{self.verb!r} sets nothing (verbs that do: {', '.join(W.SETS)})")
        if self.by not in W.SET_BY:
            raise ValueError(f"by is one of {', '.join(W.SET_BY)}")


class Door:
    def __init__(self) -> None:
        self.values = Values()

    def ask(self, ask: Ask, now: Any) -> Said | None:
        """Whether what is asked may be done, the component standing at ``now``: None, and it is
        the asker's from now on; or what must be said because it is refused."""
        term = W.SETS[ask.verb]
        why = refusal(self.values.get(ask.target, term), ask.by)
        if why:
            asked = Verb(ask.verb, ask.target, ask.to)
            return None if now == ask.to else Said(W.REFUSED, ask.target, why, asked)
        until = ask.until if ask.by == W.HAND else ""
        self.values.put(ask.target, term, left_by(ask.to, ask.by, until))
        return None

    def set_by(self, target: str, verb: str) -> str:
        """Who set what ``verb`` sets on ``target`` ("": nobody asked)."""
        value = self.values.get(target, W.SETS[verb])
        return value.by if value is not None else ""

    def release(self, target: str, verb: str, until: str) -> None:
        """What the person set there lets go, if ``until`` is what it was held for."""
        self.values.release(until, target, W.SETS[verb])


def line(said: Said, by: str, title: str = "") -> str:
    """What the person reads when a change was refused because of their own: who asked, and that
    it stays. One line, beside a button that allows it."""
    name = title or said.target
    return f"{ASKERS[by]} asked to change {name}. It stays as you set it."


def told(said: Said, title: str = "") -> str:
    """The same for whoever asked."""
    name = title or said.target
    if said.why == W.HAND:
        return f"refused: {name} stays as the person set it; they were offered to allow the change"
    return f"refused: {said.words(name)}"
