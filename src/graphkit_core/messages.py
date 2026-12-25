"""What an app says in its one place for messages, by kind (no Qt).

- **report** ("Saved test-bed.toml"): leaves by itself after ``REPORT_SECONDS``.
- **busy** ("Reading..."): stays while it lasts, until the next message.
- **problem** ("Perspective: ..."): stays until the person dismisses it or the same action
  succeeds (``solved``). A report may stand in front of it for its time. The newest problem
  replaces an older one. It says what to do about it only where that is known.

A question is never a message: it is a card (``approvals``).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

REPORT, BUSY, PROBLEM = KINDS = ("report", "busy", "problem")
REPORT_SECONDS = 10.0
SIGN = "\u26a0"  # stands before a problem: not told by its colour alone


@dataclass(frozen=True)
class Message:
    kind: str
    text: str
    about: str = ""  # which action it is about: that action's next success ends a problem
    until: float | None = None

    @property
    def shown(self) -> str:
        return f"{SIGN} {self.text}" if self.kind == PROBLEM else self.text


class Messages:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._front: Message | None = None  # a report or busy
        self._problem: Message | None = None

    def say(self, kind: str, text: str, about: str = "", seconds: float = REPORT_SECONDS) -> None:
        if kind not in KINDS:
            raise ValueError(f"a message is one of {', '.join(KINDS)}, not {kind!r}")
        if kind == PROBLEM:
            self._problem, self._front = Message(kind, text, about), None
            return
        if about:
            self.solved(about)
        until = self.clock() + seconds if kind == REPORT else None
        self._front = Message(kind, text, about, until) if text else None

    def solved(self, about: str) -> None:
        """That action went well now: its problem goes."""
        if self._problem is not None and about and self._problem.about == about:
            self._problem = None

    def dismiss(self) -> None:
        """The person sends away what is shown."""
        if self.now() is self._problem:
            self._problem = None
        self._front = None

    def now(self) -> Message | None:
        front = self._front
        if front is not None and front.until is not None and self.clock() >= front.until:
            front = self._front = None
        return front or self._problem

    def wait(self) -> float | None:
        """Seconds until what is shown leaves by itself (None: it stays)."""
        now = self.now()
        return max(0.0, now.until - self.clock()) if now and now.until is not None else None


__all__ = ["BUSY", "KINDS", "PROBLEM", "REPORT", "REPORT_SECONDS", "SIGN", "Message", "Messages"]
