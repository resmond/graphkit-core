"""Values that know who set them, and the order when a change meets one.

A value a rule can change (how much of a component shows, its attention, where it stands, its
size) carries **who set it**: a rule, a script, an agent, or the person's hand. One the person
set also carries **what releases it**: the activity ends (typing, a draft), the work moves on
(something asked for), asked again (something moved, sized or folded: until the person changes
it or asks for the default), or let go (a pin).

**The order** (agreed 2026-12-27):

- a value set by hand holds until it is released, and until then nobody else changes it: no
  rule, no script, no agent, and no consequence of the person's own act elsewhere;
- a script ranks as an agent does: either may change what a rule set, and neither what the
  person set;
- what follows from the person's act is set by the rule, with no hold; it may change what a script
  or an agent set, as the person themselves may (the owner, 2026-12-27);
- when the person has paused a script, an agent changes nothing;
- a change that is refused is said (``refusal`` gives the reason), not dropped.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from graphkit_core.components import words as W

RANK = {W.RULE: 0, W.SCRIPT: 1, W.AGENT: 1, W.HAND: 2}
PAUSED = "the script is paused"  # why an agent's change is refused, besides who holds the value


@dataclass(frozen=True)
class Value:
    """What a term stands at, who set it, and for one the person set what lets go of it."""

    value: Any
    by: str = W.RULE
    until: str = ""

    def __post_init__(self) -> None:
        if self.by not in W.SET_BY:
            raise ValueError(f"set by: {self.by!r} is not one of {', '.join(W.SET_BY)}")
        if self.by == W.HAND and self.until not in W.UNTIL:
            raise ValueError(
                f"until: a value set by hand says what releases it, not {self.until!r}"
            )
        if self.by != W.HAND and self.until:
            raise ValueError("until: only a value set by hand is held until something")

    @property
    def held(self) -> bool:
        """The person set it, and it has not been released."""
        return self.by == W.HAND

    def released(self) -> Value:
        """As it stands, and the rule's from now on."""
        return Value(self.value)


def left_by(value: Any, who: str, until: str = "") -> Value:
    """The value as an act of ``who`` leaves it. The person's own act holds only when something
    says what releases it; without that it is the rule's, as what follows from an act is."""
    if who == W.HAND:
        return Value(value, W.HAND, until) if until else Value(value)
    return Value(value, who)


def refusal(was: Value | None, who: str, leads: str = W.PERSON, follows: str = "") -> str:
    """Why ``who`` may not change a value that stands as ``was``: who holds it (``hand``,
    ``agent`` or ``script``), or that the script is paused; "" when the change may be made.
    ``leads``: who leads now (the situation). ``follows``: for a rule's change, whose act it
    follows from: one that follows from the person's meets only what the person set."""
    if who == W.AGENT and leads == W.SCRIPT_PAUSED:
        return PAUSED
    if was is None:
        return ""
    if was.held:
        return "" if who == W.HAND else W.HAND
    if who == W.RULE and follows == W.HAND:
        return ""
    return "" if RANK[who] >= RANK[was.by] else was.by


class Values:
    """The values of every component's terms, each with who set it."""

    def __init__(self) -> None:
        self._all: dict[tuple[str, str], Value] = {}

    def get(self, component: str, term: str) -> Value | None:
        return self._all.get((component, term))

    def put(self, component: str, term: str, value: Value) -> None:
        self._all[component, term] = value

    def of(self, term: str) -> dict[str, Value]:
        """Each component's value of one term."""
        return {c: v for (c, t), v in self._all.items() if t == term}

    def release(
        self,
        until: str,
        component: str | None = None,
        term: str | None = None,
        but: Callable[[str], bool] | None = None,
    ) -> list[tuple[str, str]]:
        """What the person set lets go: every value held until ``until`` (of one component, of
        one term, or of all ``but`` the components that says yes to) is the rule's from now on.
        Returns the (component, term) released."""
        out = []
        for (c, t), v in list(self._all.items()):
            if not (v.held and v.until == until and component in (None, c) and term in (None, t)):
                continue
            if but is None or not but(c):
                self._all[c, t] = v.released()
                out.append((c, t))
        return out

    def copy(self) -> Values:
        other = Values()
        other._all = dict(self._all)
        return other

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Values) and other._all == self._all

    def __hash__(self) -> int:
        return hash(frozenset(self._all.items()))
