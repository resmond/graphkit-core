"""The line of the capture window: the words as they are heard, and Go (qt-graphkit D51, no Qt).

- ``Line``: words that are **settled** stay as they are; the ``tail`` may still change. A word is
  settled when two looks at the same sound in a row agree on it, or when its stretch has ended. The
  last word of a look is held back, not even shown: it may be cut in half. So is what comes after a
  word with asterisks, which is a recogniser's guess at half a word. What a person edits is
  settled, and words heard later come after it.
- ``Capture``: the line with its microphone, discard and Go. Nothing leaves the line without Go,
  which waits a moment for the words already said. Each Go is a line in ``HeardLog``.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Protocol

from graphkit_core.talk.controls import LISTENING, OFF, ON, Talk
from graphkit_core.talk.log import SpokenLog

GO_WAITS = 3.0  # seconds for the last words, at most
NOTE_STAYS = 6.0
EMPTY = "Speak, or type"


def _bare(word: str) -> str:
    return "".join(c for c in word.casefold() if c.isalnum()) or word


def after_taken(taken: Sequence[str], words: Sequence[str]) -> int:
    """How many of ``words`` are the ones already ``taken``, which a later look may have heard a
    little differently: the beginning that needs the fewest changes."""
    a, b = [_bare(w) for w in taken], [_bare(w) for w in words]
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(last[j - 1] + (x != y), last[j] + 1, row[-1] + 1))
    return min(range(len(row)), key=lambda j: (row[j], abs(j - len(a))))


def joined(*parts: str) -> str:
    out = ""
    for part in parts:
        out += part if not out or not part or out[-1].isspace() else f" {part}"
    return out


class Line:
    def __init__(self) -> None:
        self.text = ""  # settled, and the person's
        self.tail = ""  # may still change
        self.held = ""  # the end of the last look, not shown yet
        self._taken: list[str] = []  # the words of the present stretch that are in ``text``
        self._look: list[str] = []  # the last look at it

    @property
    def shown(self) -> str:
        return joined(self.text, self.tail)

    def so_far(self, heard: str) -> None:
        """Another look at the stretch going on."""
        words, before = heard.split(), self._look[after_taken(self._taken, self._look) :]
        new, agreed = words[after_taken(self._taken, words) :], 0
        for x, y in zip(new[:-1], before, strict=False):
            if "*" in x or _bare(x) != _bare(y):
                break
            agreed += 1
        self._take(new[:agreed])
        rest = new[agreed:]
        shown = next((i for i, w in enumerate(rest[:-1]) if "*" in w), max(len(rest) - 1, 0))
        self.tail, self.held = " ".join(rest[:shown]), " ".join(rest[shown:])
        self._look = words

    def ended(self, heard: str) -> None:
        """The stretch is over; all its words."""
        words = heard.split()
        self._take(words[after_taken(self._taken, words) :])
        self.tail, self.held, self._taken, self._look = "", "", [], []

    def keep(self) -> None:
        """Nothing better comes: what there is of the stretch is settled as it is."""
        self._take([w for w in (*self.tail.split(), *self.held.split()) if "*" not in w])
        self.tail = self.held = ""

    def edited(self, shown: str) -> None:
        """The person changed the line. Where they changed the tail too, it is theirs."""
        rest = self.shown[len(self.text) :] if self.tail else ""
        if rest and shown.endswith(rest):
            self.text = shown[: -len(rest)]
        elif rest and shown.endswith(self.tail):
            self.text = shown[: -len(self.tail)]
        else:
            self._taken += self.tail.split()
            self.text, self.tail = shown, ""

    def _take(self, words: Sequence[str]) -> None:
        self._taken += words
        self.text = joined(self.text, " ".join(words))


class HeardLog(SpokenLog):
    """What was heard and what was sent, to learn from the difference: text only."""

    def went(self, heard: str, sent: str, to: str, waited: float) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self.write(
            {"time": now, "heard": heard, "sent": sent, "to": to, "waited": round(waited, 2)}
        )


class Outlet(Protocol):
    """Where Go sends the line (``graphkit_core.heard.Outlet``)."""

    watchers: list[Callable[[], None]]  # called when one of these has changed
    status: str  # what became of the last one, until that is settled
    aim: str  # what Go would do now

    def send(self, text: str) -> tuple[str, str]: ...  # where it went; what to say for a while
    def dismiss(self) -> None: ...  # the person does not want to see ``status`` any more


class Capture:
    """``changed`` is called after anything here changed."""

    def __init__(self, talk: Talk, after, outlet: Outlet) -> None:
        self.talk, self._after, self.outlet = talk, after, outlet
        self.log: HeardLog | None = None
        self.changed: Callable[[], None] = lambda: None
        self.line = Line()
        self.note = ""  # for a moment
        self._heard: list[str] = []
        self._going = 0.0  # since when
        self._unwait: Callable[[], None] | None = None
        self._unnote: Callable[[], None] | None = None
        talk.on_words = self._words
        talk.watch(self._talk_changed)
        outlet.watchers.append(lambda: self.changed())

    # ---- what is shown -----------------------------------------------------------------------
    @property
    def listening(self) -> bool:
        return self.talk.listens

    @property
    def going(self) -> bool:
        return bool(self._going)

    @property
    def why(self) -> str:
        """Why it cannot hear, though the person wants it to."""
        row = self.talk.row(LISTENING)
        return row.why if row.choice != OFF and not self.listening else ""

    @property
    def shown(self) -> bool:
        """Whether there is anything to show."""
        on = self.talk.row(LISTENING).choice != OFF
        waits = self.note or self._going or self.outlet.status
        return on or bool(self.line.shown.strip() or waits)

    @property
    def says(self) -> str:
        """Beside the words: why it cannot hear."""
        return f"Cannot hear you: {self.why}" if self.why else ""

    @property
    def hint(self) -> str:
        """In the line while it is empty: what became of the last one, else what Go would do."""
        return self.note or self.outlet.status or self.says or f"{EMPTY}. {self.outlet.aim}"

    # ---- the words ---------------------------------------------------------------------------
    def _words(self, text: str, whole: bool) -> None:
        if whole:
            self.line.ended(text)
            self._heard.append(text)
        else:
            self.line.so_far(text)
        if text:
            self.note = ""
        self.changed()

    def _talk_changed(self) -> None:
        if not self.talk.words_may_come:
            if self.line.tail or self.line.held:  # it broke off
                self._heard.append(joined(self.line.tail, self.line.held))
                self.line.keep()
            if self._going:
                self._go_now()
        self.changed()

    def edited(self, shown: str) -> None:
        self.line.edited(shown)
        self.changed()

    # ---- the person's buttons ----------------------------------------------------------------
    def microphone(self) -> None:
        self.talk.choose(LISTENING, OFF if self.listening else ON)

    def discard(self) -> None:
        """Empty the line; an empty one: stop listening, and the window goes."""
        if self._going:
            self._unwait()
            self._going = 0.0
        empty = not self.line.shown.strip()
        self.talk.drop_words()
        self._clear()
        if empty:
            self.outlet.dismiss()
            self.note = ""
            self.talk.choose(LISTENING, OFF)
        self.changed()

    def go(self) -> None:
        if self._going or not (self.line.shown.strip() or self.talk.words_may_come):
            return
        self._going = began = time.monotonic()

        def ready() -> None:
            if self._going == began:
                self._go_now()

        def too_long() -> None:
            if self._going == began:
                self.line.keep()
                self.talk.drop_words()
                self._go_now()

        self._unwait = self._after(GO_WAITS, too_long)
        self.changed()
        self.talk.cut_words(ready)

    def _go_now(self) -> None:
        began, self._going = self._going, 0.0
        self._unwait()
        sent, heard = self.line.shown.strip(), joined(*self._heard)
        self._clear()
        if sent:
            to, note = self.outlet.send(sent)
            if self.log is not None:
                self.log.went(heard, sent, to, time.monotonic() - began)
            self._say(note)
        self.changed()

    def _say(self, note: str) -> None:
        if self._unnote is not None:
            self._unnote()

        def over() -> None:
            self._unnote = None
            self.note = ""
            self.changed()

        self.note = note
        self._unnote = self._after(NOTE_STAYS, over) if note else None

    def _clear(self) -> None:
        self.line, self._heard = Line(), []
