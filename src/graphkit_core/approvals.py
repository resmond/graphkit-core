"""Questions that wait for the person: calls that need approval, one after another (no Qt).

A model asks for a tool that changes something. ``Approvals.ask`` keeps the call as a ``Question``:
the tool, its arguments, who asks, and its words (``tools.words_for``). A host shows what waits
(the oldest first), and the person answers when they like. The caller holds ``Question.answer``, a
``Later``: True, False, or an error that says why the question went. ``tools.when_approved`` runs
the call from it.

- A question is answered once. What comes after that does nothing, so a click at the very moment
  a question is withdrawn can never run its action.
- It is **withdrawn** when nobody waits for it any more: the caller stopped, left or gave up.
- The arguments are copied when it is asked: what runs is what was shown.
- A question may have a ``limit`` (seconds). The editor link's have one, since a client can give
  up without saying so (``LINK_SECONDS``). The chat's have none.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.tools import Later, ToolSpec, Words, words_for

WAITING, APPROVED, REFUSED, WITHDRAWN = STATES = ("waiting", "approved", "refused", "withdrawn")
LINK_SECONDS = 600.0  # how long a question over the editor link waits
DETAIL_CHARS = 300  # a longer line of detail is cut until the person asks for all of it
GUARD_SECONDS = 0.5  # a click this soon was meant for what stood there before
GONE = "Claude no longer waits for it"


@dataclass(eq=False)
class Question:
    number: int
    spec: ToolSpec
    args: Mapping[str, Any]
    words: Words
    who: str
    asked: float
    owner: Any = None
    limit: float | None = None
    state: str = WAITING
    why: str = ""  # withdrawn: why
    answer: Later = field(default_factory=lambda: Later("waiting for the person's approval"))

    def outcome(self) -> str:
        """One line on how it stands, for a transcript or the place for messages."""
        q = self.words.question
        return {
            WAITING: f"Waiting for your answer: {q}",
            APPROVED: f"You said yes: {q}",
            REFUSED: f"You said no: {q}",
            WITHDRAWN: f"Withdrawn: {self.why or GONE}. {q}",
        }[self.state]


class Approvals:
    """What waits for the person's answer. ``changed`` is called with each question that was asked,
    answered or withdrawn."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._waiting: list[Question] = []
        self._count = 0
        self._listeners: list[Callable[[Question], None]] = []

    def subscribe(self, listener: Callable[[Question], None]) -> None:
        self._listeners.append(listener)

    @property
    def waiting(self) -> tuple[Question, ...]:
        """The questions with no answer yet, the oldest first."""
        return tuple(self._waiting)

    @property
    def first(self) -> Question | None:
        return self._waiting[0] if self._waiting else None

    def ask(
        self,
        spec: ToolSpec,
        args: Mapping[str, Any],
        who: str,
        owner: Any = None,
        limit: float | None = None,
    ) -> Question:
        """A new question. ``owner``: whoever waits for it, for ``withdraw_all``."""
        self._count += 1
        kept = copy.deepcopy(dict(args))
        q = Question(
            self._count, spec, kept, words_for(spec, kept), who, self.clock(), owner, limit
        )
        self._waiting.append(q)
        # the answer is the one truth: whoever resolves it (a click, a client that left) ends it
        q.answer.then(lambda yes, gone: self._ended(q, yes, gone))
        self._say(q)
        return q

    def reply(self, question: Question, yes: bool) -> bool:
        """The person's answer; False when it came too late to count."""
        self.expire()
        if question.state != WAITING:
            return False
        question.answer.resolve(bool(yes))
        return True

    def withdraw(self, question: Question, why: str = GONE) -> None:
        question.answer.resolve(why, error=True)

    def withdraw_all(self, owner: Any = None, why: str = GONE) -> None:
        """Every question of ``owner``; without one, every question there is."""
        for q in self.waiting:
            if owner is None or q.owner is owner:
                self.withdraw(q, why)

    def expire(self) -> None:
        """Withdraw what has waited longer than its limit."""
        now = self.clock()
        for q in self.waiting:
            if q.limit is not None and now - q.asked >= q.limit:
                self.withdraw(q, "nobody waited for it any more")

    def _ended(self, q: Question, yes: Any, gone: bool) -> None:
        q.state = WITHDRAWN if gone else APPROVED if yes is True else REFUSED
        q.why = str(yes) if gone else ""
        self._waiting.remove(q)
        self._say(q)

    def _say(self, q: Question) -> None:
        for listener in list(self._listeners):
            listener(q)


def cut(line: str, most: int = DETAIL_CHARS) -> tuple[str, bool]:
    """A line of detail as it is first shown, and whether some of it is missing."""
    return (line, False) if len(line) <= most else (line[: most - 1].rstrip() + "\u2026", True)


__all__ = [
    "APPROVED",
    "DETAIL_CHARS",
    "GONE",
    "GUARD_SECONDS",
    "LINK_SECONDS",
    "REFUSED",
    "STATES",
    "WAITING",
    "WITHDRAWN",
    "Approvals",
    "Question",
    "cut",
]
