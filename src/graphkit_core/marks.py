"""Marks: numbered references to things on the screen, so a person and an agent mean the same one.

The person marks an element (a host chooses the gesture) and can then write "#1 is too small".
A mark keeps its number until all are cleared, also when others are taken away, so a number in a
conversation never changes its meaning. The host says what is marked by a name of its own
(``graphkit_core.guide``'s target names) and draws the marks (``on_change``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

PERSON, AGENT = "person", "agent"


@dataclass(frozen=True)
class Mark:
    number: int
    target: str
    title: str
    by: str = PERSON


class Marks:
    def __init__(self) -> None:
        self._marks: dict[int, Mark] = {}
        self._next = 1
        self.on_change: Callable[[], None] = lambda: None

    def __iter__(self):
        return iter(list(self._marks.values()))

    def __len__(self) -> int:
        return len(self._marks)

    def get(self, number: int) -> Mark | None:
        return self._marks.get(number)

    def of(self, target: str) -> Mark | None:
        return next((m for m in self._marks.values() if m.target == target), None)

    def add(self, target: str, title: str, by: str = PERSON) -> Mark:
        """Mark ``target``; its mark as it is, if it has one."""
        if (known := self.of(target)) is not None:
            return known
        mark = self._marks[self._next] = Mark(self._next, target, title, by)
        self._next += 1
        self.on_change()
        return mark

    def toggle(self, target: str, title: str, by: str = PERSON) -> Mark | None:
        """Mark it, or take its mark away (None)."""
        known = self.of(target)
        if known is None:
            return self.add(target, title, by)
        del self._marks[known.number]
        self.on_change()
        return None

    def clear(self) -> None:
        """No marks, and numbers start at 1 again."""
        self._marks, self._next = {}, 1
        self.on_change()

    def clear_by(self, by: str) -> None:
        """Take away what ``by`` marked; the numbers of the rest stay, and stay used."""
        kept = {n: m for n, m in self._marks.items() if m.by != by}
        if len(kept) != len(self._marks):
            self._marks = kept
            self.on_change()
