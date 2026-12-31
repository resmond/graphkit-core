"""Cues: words of what is said aloud, tied to something on the screen (unit 3 of the
live reviews, qt-graphkit D53).

    { say = "Thirteen other modules", show = ["node:..."], links = true }

``say`` is a phrase of the callout's ``spoken`` or ``spoken_more``. When the voice comes to it, what
``show`` names lights up and the rest steps back a little. ``links``: also the links between these
nodes and the callout's own target. One cue is strong at a time; those before it stay faintly lit
until the callout ends, and then the window is as it was.

``CueRun`` says when. The moments come from whoever speaks (``talk.timing``); with Speaking off the
cues run at reading pace. A host only draws them (``guide.Display.show_cues``).

The first version shows nodes. Other targets (lines of code, panels) may follow: ``KINDS``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

KINDS = ("node:",)  # what a cue can show
MAX_CUES, MAX_SHOWN, MAX_SAY = 20, 60, 120
READING = 15.0  # characters a second, about what a voice does
REST = 0.8  # s between the summary and the rest, when nobody speaks


class CueError(ValueError):
    """What is wrong with a cue, in words for whoever wrote it."""


@dataclass(frozen=True)
class Cue:
    say: str
    show: tuple[str, ...]
    links: bool = False


CUES_SCHEMA = {
    "type": "array",
    "maxItems": MAX_CUES,
    "description": "What to light up while you speak: when the voice comes to the words say (a "
    "phrase exactly as it stands in spoken or spoken_more), the targets in show light up and the "
    "rest of the graph steps back; what came before stays faintly lit. Only nodes for now "
    "(node:<id>). links: also the links between them and the callout's target. Give the cues in "
    "the order they are said. They run without sound too.",
    "items": {
        "type": "object",
        "properties": {
            "say": {"type": "string"},
            "show": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "links": {"type": "boolean"},
        },
        "required": ["say", "show"],
        "additionalProperties": False,
    },
}


def read_cues(data: Any, spoken: str = "", spoken_more: str = "") -> tuple[Cue, ...]:
    """The cues as written in a tool's call or a script, checked against what is spoken."""
    if not isinstance(data, list | tuple):
        raise CueError("cues is a list, as [{ say = ..., show = [...] }]")
    if len(data) > MAX_CUES:
        raise CueError(f"cues: {len(data)}, at most {MAX_CUES}")
    made = tuple(_read(entry) for entry in data)
    for cue in made:
        if not stands(cue.say, spoken, spoken_more):
            raise CueError(f"cues: {cue.say!r} does not stand in spoken or spoken_more")
    return made


def stands(say: str, *texts: str) -> bool:
    """Whether the phrase stands in one of these texts, as whole words."""
    return any(_places(say, text) for text in texts)


def _read(entry: Any) -> Cue:
    if isinstance(entry, Cue):
        return entry
    if not isinstance(entry, Mapping):
        raise CueError("cues: each is { say = ..., show = [...] }")
    if more := sorted(set(entry) - {"say", "show", "links"}):
        raise CueError(f"cues: {', '.join(map(str, more))} is not known here")
    say, show, links = entry.get("say"), entry.get("show"), entry.get("links", False)
    if not isinstance(say, str) or not re.search(r"\w", say) or len(say) > MAX_SAY:
        raise CueError(f"cues: say is a phrase of what is spoken, at most {MAX_SAY} characters")
    if (
        not isinstance(show, list | tuple)
        or not 1 <= len(show) <= MAX_SHOWN
        or not all(isinstance(s, str) for s in show)
    ):
        raise CueError(f"cues: {say!r}: show is a list of 1 to {MAX_SHOWN} targets")
    for name in show:
        if not name.startswith(KINDS) or name in KINDS:
            raise CueError(f"cues: {say!r}: only nodes can be shown yet (node:<id>), not {name}")
    if not isinstance(links, bool):
        raise CueError(f"cues: {say!r}: links is true or false")
    return Cue(" ".join(say.split()), tuple(dict.fromkeys(show)), links)


def _places(say: str, text: str) -> list[int]:
    """Where the phrase begins in ``text``, as whole words, whatever its capitals."""
    words = r"\s+".join(re.escape(w) for w in say.split())
    return [m.start() for m in re.finditer(rf"(?<!\w){words}(?!\w)", text, re.I)]


def placed(cues: Sequence[Cue], texts: Sequence[str]) -> list[list[tuple[int, Cue]]]:
    """For each text, where its cues begin. They are in the order they are said, so each is looked
    for after the one before it, and from the start only if it is not there."""
    out: list[list[tuple[int, Cue]]] = [[] for _ in texts]
    at = (0, -1)
    for cue in cues:
        found = [(i, p) for i, text in enumerate(texts) for p in _places(cue.say, text)]
        if found:
            at = next((f for f in found if f > at), found[0])
            out[at[0]].append((at[1], cue))
    for some in out:
        some.sort(key=lambda entry: entry[0])
    return out


class CueRun:
    """The cues of the open callout, each begun at its moment. ``after``: the host's timer;
    ``show``: draws those begun until now, the last one strongly (none: as it was)."""

    def __init__(
        self,
        after: Callable[[float, Callable[[], None]], Callable[[], None]],
        show: Callable[[Sequence[Cue]], None],
    ) -> None:
        self.after, self.show = after, show
        self.begun: tuple[Cue, ...] = ()
        self._texts: tuple[str, ...] = ()
        self._placed: list[list[tuple[int, Cue]]] = []
        self._waiting: list[tuple[Cue, Callable[[], None]]] = []  # with how to cancel each

    def open(self, cues: Sequence[Cue], texts: Sequence[str]) -> None:
        """A callout opened; ``texts``: its summary and its rest, as they are said."""
        self.over()
        self._texts = tuple(texts)
        self._placed = placed(cues, self._texts)

    def begin(self, text: str, moment: Callable[[int], float]) -> None:
        """A voice begins ``text`` now. ``moment``: when it comes to a character, in seconds."""
        self.halt()
        if text in self._texts:
            for at, cue in self._placed[self._texts.index(text)]:
                self._plan(moment(at), cue)

    def read(self, pace: float = 1.0) -> None:
        """Nobody speaks: all of it at reading pace, from now on."""
        self.halt()
        start = 0.0
        for text, cues in zip(self._texts, self._placed, strict=True):
            for at, cue in cues:
                self._plan(start + at / (READING * pace), cue)
            start += len(text) / (READING * pace) + REST

    def _plan(self, seconds: float, cue: Cue) -> None:
        self._waiting.append((cue, self.after(max(seconds, 0.0), lambda: self._now(cue))))

    def _now(self, cue: Cue) -> None:
        self._waiting = [w for w in self._waiting if w[0] is not cue]
        self.begun = (*(c for c in self.begun if c is not cue), cue)
        self.show(self.begun)

    def said(self) -> None:
        """The text was said to its end: a cue that was expected later comes now."""
        late = [cue for cue, _ in self._waiting]
        self.halt()
        if late:
            self.begun = (*(c for c in self.begun if c not in late), *late)
            self.show(self.begun)

    def skip(self, text: str) -> None:
        """``text`` was said before: its cues are lit."""
        if text in self._texts:
            some = [cue for _, cue in self._placed[self._texts.index(text)]]
            if some:
                self.begun = (*(c for c in self.begun if c not in some), *some)
                self.show(self.begun)

    def halt(self) -> None:
        """The speech stopped: what is lit stays as it is."""
        waiting, self._waiting = self._waiting, []
        for _, cancel in waiting:
            cancel()

    def over(self) -> None:
        """The callout ended: as it was before."""
        self.halt()
        lit, self.begun = self.begun, ()
        self._texts, self._placed = (), []
        if lit:
            self.show(())
