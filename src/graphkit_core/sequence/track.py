"""The one cursor of a sequence, and what a window needs to show it and to move it (no Qt;
unit 1 of the live reviews, qt-graphkit D49).

``Cursor`` says where one is. However many windows show it, there is one, and it lives here: a
window moves it (``go``) and every window is told (``watch``). Going to where one is already tells
nobody, so two windows cannot keep each other busy.

``Track`` is a sequence as a window sees it: the strip to draw, the notes on the present step, and
the moves. What a move does is the sequence's own business: in a review it turns a page, in a guide
script it points at something else.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from graphkit_core.sequence.model import Strip

START = ""  # before the first step
Watcher = Callable[[str], None]  # told what changed: "step", or a word of the sequence's own


class Cursor:
    """Where one is among steps with names, and which of them were reached."""

    def __init__(
        self, steps: Iterable[str] = (), at: str = START, seen: Iterable[str] = ()
    ) -> None:
        self._steps = tuple(steps)
        self.at = at
        self.seen: list[str] = list(seen)  # in the order they were first reached
        self._watchers: list[Watcher] = []

    @property
    def steps(self) -> tuple[str, ...]:
        return self._steps

    def go(self, step: str) -> bool:
        """To ``step``, or to the START; whether that was a move."""
        if step != START and step not in self.steps:
            raise ValueError(f"a step is one of {', '.join(self.steps)}, not {step!r}")
        if step and step not in self.seen:
            self.seen.append(step)
        if step == self.at:
            return False
        self.at = step
        self.tell("step")
        return True

    def watch(self, changed: Watcher) -> Callable[[], None]:
        """``changed(what)`` after each change; call the result to end it."""
        self._watchers.append(changed)

        def unwatch() -> None:
            if changed in self._watchers:
                self._watchers.remove(changed)

        return unwatch

    def tell(self, what: str) -> None:
        for changed in list(self._watchers):
            changed(what)

    @property
    def number(self) -> int:
        """Which step this is, from 1; 0 at the start."""
        return self.steps.index(self.at) + 1 if self.at else 0

    @property
    def next(self) -> str | None:
        return self.steps[self.number] if self.number < len(self.steps) else None

    @property
    def previous(self) -> str | None:
        """The step before; the start before the first one."""
        return None if not self.at else self.steps[self.number - 2] if self.number > 1 else START


@dataclass(frozen=True)
class Piece:
    """A part of what there is to say: Markdown, under a short heading of ours."""

    text: str
    head: str = ""


@dataclass(frozen=True)
class Notes:
    """What a presenter wants beside the strip. Texts may come from a file: they are data."""

    title: str  # the present step, large
    words: tuple[Piece, ...] = ()
    next_title: str = ""  # "": nothing comes after this
    next_words: str = ""
    waits: str = ""  # what has to happen for this step to be done
    came: str = ""  # what did happen
    problem: str = ""
    over: bool = False  # it has ended
    do: str = ""  # what waits for the person elsewhere, as they would be told: "Click View"
    spoken: str = ""  # what a voice says of it, if that is known: to follow along
    coming: bool = False  # the step was entered, and its words are not there yet


class Track:
    """A sequence with a cursor. A kind of sequence gives ``strip`` and ``notes``, and ``go`` where
    moving does more than move."""

    def __init__(self, cursor: Cursor) -> None:
        self.cursor = cursor

    def strip(self) -> Strip:
        raise NotImplementedError

    def notes(self) -> Notes:
        raise NotImplementedError

    def watch(self, changed: Watcher) -> Callable[[], None]:
        return self.cursor.watch(changed)

    def go(self, step: str) -> None:
        self.cursor.go(step)

    def start(self) -> None:
        self.go(START)

    def previous(self) -> None:
        if (step := self.cursor.previous) is not None:
            self.go(step)

    def next(self) -> None:
        if (step := self.cursor.next) is not None:
            self.go(step)

    def end(self) -> None:
        """To the last step. It does not end anything by itself."""
        if self.cursor.steps:
            self.go(self.cursor.steps[-1])
