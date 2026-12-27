"""One stage at a time, and the way back (no Qt; qt-graphkit D47, provisional).

What a window is about now is its **stage**: the graph, a proposed change, the code of a lens's
member. A new subject takes the stage and the old one leaves the view whole, with everything that
belongs to it. Nothing of it is lost: the host hides it and shows it again, it clears nothing.

- ``on_stage`` says which subject has the stage, from what is open.
- ``Path`` is the way back: the stages that were opened, the first one always the start. Going to an
  earlier one keeps the later ones, to go forward again, until something new is opened from there.
- ``crumbs`` is the path as a line of at most so many pieces, long titles shortened in the middle.

It is no history of operations: that is the *trail* (``perspective.trail``), which records what was
done in the graph and takes a step back by undoing it. A stage is left and entered, never undone.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

GRAPH, REVIEW, CODE = "graph", "review", "code"
MOST = 8  # pieces of the line
LONG = 48  # characters of a title
LONGEST = (64, 48, 36, 28, 20, 14)  # characters of a title: the first that fits
WORDS = {GRAPH: "Start", REVIEW: "Review", CODE: "Code"}


@dataclass(frozen=True)
class Stage:
    """``key``: which one of its kind ("": it has none yet, so the first that has one is it)."""

    kind: str
    key: str = ""
    title: str = ""

    @property
    def says(self) -> str:
        word = WORDS.get(self.kind, self.kind)
        return f"{word}: {self.title}" if self.title else word


def on_stage(review: Stage | None = None, code: Stage | None = None) -> Stage | None:
    """The subject that takes the stage from the graph (None: the graph has it). ``review``: the
    review whose panel is open; ``code``: the lens member whose code is open."""
    return review or code


def shorten(text: str, most: int = LONG) -> str:
    """``text`` with its middle left out: both ends say what it is."""
    if len(text) <= most:
        return text
    head = (most - 1) // 2
    return f"{text[:head].rstrip()}…{text[-(most - 1 - head) :].lstrip()}"


@dataclass(frozen=True)
class Crumb:
    number: int  # its place in the path, from 0
    text: str
    full: str
    where: str  # "earlier", "here" or "later"

    @property
    def tip(self) -> str:
        does = {"earlier": "Go back to", "here": "You are here:", "later": "Go forward to"}
        return f"{does[self.where]} {self.full}"


class Path:
    def __init__(self, start: str = "") -> None:
        self.stages = [Stage(GRAPH, "", start)]
        self.at = 0

    @property
    def now(self) -> Stage:
        return self.stages[self.at]

    def restart(self, title: str = "") -> None:
        """Another start: what was opened from the last one is gone."""
        self.stages, self.at = [Stage(GRAPH, "", title)], 0

    def call_start(self, title: str) -> None:
        self.stages[0] = Stage(GRAPH, "", title)

    def open(self, stage: Stage) -> None:
        """``stage`` is in view now. One that is on the path already is gone to; a new one goes
        after the present one, and what was after that is dropped."""
        if stage.kind == GRAPH:
            self.at = 0
            return
        now = self.now
        if now.kind == stage.kind and (not now.key or now.key == stage.key):
            self.stages[self.at] = stage
            return
        for n, other in enumerate(self.stages):
            if (other.kind, other.key) == (stage.kind, stage.key):
                self.stages[n], self.at = stage, n
                return
        del self.stages[self.at + 1 :]
        self.stages.append(stage)
        self.at += 1

    def go(self, number: int) -> Stage:
        if not 0 <= number < len(self.stages):
            raise ValueError(f"there is no stage {number}")
        self.at = number
        return self.now

    def has(self, by: int) -> bool:
        return 0 <= self.at + by < len(self.stages)

    def crumbs(self, most: int = MOST, long: int = LONG) -> tuple[list[Crumb], list[Crumb]]:
        """(the pieces of the line, those for the menu in its middle). The start and the stages
        around the present one are in the line."""
        pieces = [
            Crumb(
                n,
                shorten(s.says, long),
                s.says,
                "here" if n == self.at else "earlier" if n < self.at else "later",
            )
            for n, s in enumerate(self.stages)
        ]
        if len(pieces) <= most:
            return pieces, []
        first = min(max(self.at - (most - 1) // 2, 1), len(pieces) - (most - 1))
        line = [pieces[0], *pieces[first : first + most - 1]]
        return line, [p for p in pieces if p not in line]

    def fitted(
        self, fits: Callable[[list[Crumb], list[Crumb]], bool]
    ) -> tuple[list[Crumb], list[Crumb]]:
        """The pieces with the longest titles that fit (``fits`` tries them), else the shortest."""
        for long in LONGEST:
            line, rest = self.crumbs(long=long)
            if fits(line, rest):
                break
        return line, rest

    def describe(self) -> list[dict[str, object]]:
        """For an agent: the stages, and which one is in view."""
        return [
            {"target": f"path.{n}", "stage": s.says, "here": n == self.at}
            for n, s in enumerate(self.stages)
        ]


def start_title(labels: Sequence[str]) -> str:
    """What the graph is called in the path: its one seed, else how much it shows."""
    if len(labels) == 1:
        return labels[0]
    return f"{len(labels)} nodes" if labels else ""


__all__ = [
    "CODE",
    "GRAPH",
    "REVIEW",
    "Crumb",
    "Path",
    "Stage",
    "on_stage",
    "shorten",
    "start_title",
]
