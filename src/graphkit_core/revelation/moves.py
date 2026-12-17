"""A change to the code as moves (D66): which span moves, from where, to where. The unified
diff stays the **record**, kept apart from how the change is revealed (the owner's post 0a).

A view of a change has a **tense** (for now): **proposal**, the code as it is, a trail from the
span (a dot) to where it would go (an arrow); **history**, the code as it is after the change,
a trail from where the span was (a dot) to where it is (an arrow).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from graphkit_core.perspective.compose_rules import Outcome
from graphkit_core.perspective.format import RuleSet
from graphkit_core.perspective.propose import Proposal, Reordered, reorder, reordered_for

TENSES = ("proposal", "history")


@dataclass(frozen=True)
class Move:
    span: str  # the moving span's stable identity (the graph's block id)
    lines: tuple[int, int]  # its first and last line, numbered as the code is now
    before: int  # the line it goes in front of


@dataclass(frozen=True)
class CodeChange:
    """A change to ``source`` (the code as it is): its moves, the order of its lines after it
    (as their numbers now), and the record."""

    source: str
    record: Proposal
    after: tuple[int, ...]
    moves: tuple[Move, ...]

    def order(self, tense: str, keys: Iterable[int]) -> list[int]:
        """``keys`` (line numbers now) in the order the tense shows them."""
        if tense not in TENSES:
            raise ValueError(f"a tense is one of {', '.join(TENSES)}, not {tense!r}")
        wanted = set(keys)
        if tense == "proposal":
            return sorted(wanted)
        return [k for k in self.after if k in wanted]

    def numbers(self, tense: str) -> dict[int, int]:
        """Each line's number in the tense's code (history: after the change)."""
        if tense == "history":
            return {k: i for i, k in enumerate(self.after, 1)}
        return {k: k for k in self.after}


def _change(r: Reordered, source: str) -> CodeChange:
    moves = tuple(Move(m.span, m.lines, m.before) for m in r.moves)
    return CodeChange(source, r.proposal, r.order, moves)


def code_change(
    source: str, function: str, rows: Sequence[Mapping[str, Any]], file: str = "code"
) -> CodeChange:
    """The code-order change for a repeat form's ``rows`` (rows marked ``moved: up``)."""
    return _change(reorder(source, function, rows, file), source)


def change_for(
    rule_set: RuleSet | None, outcome: Outcome, read: Callable[[str], str]
) -> CodeChange | None:
    """The change a chosen rule set proposes for what ``outcome`` shows (None: none)."""
    text: dict[str, str] = {}

    def remember(file: str) -> str:
        text[file] = read(file)
        return text[file]

    found = reordered_for(rule_set, outcome, remember)
    return _change(found, next(iter(text.values()))) if found is not None else None
