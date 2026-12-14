"""The line of the capture window: the words as they are heard, and Go (qt-graphkit D51, no Qt).

- ``Line``: words that are **settled** stay as they are; the ``tail`` may still change. A word is
  settled when two looks at the same sound in a row agree on it, or when its stretch has ended. The
  last word of a look is held back, not even shown: it may be cut in half. So is what comes after a
  word with asterisks, which is a recogniser's guess at half a word. What a person edits is
  settled, and words heard later come after it.
- ``Capture``: the line with its microphone, discard and Go. Nothing leaves the line without Go,
  which waits a moment for the words already said. The trigger word is Go too, but does not send
  what the person has just changed by hand. Each Go is a line in ``HeardLog``.
- ``Answers``: with Spoken answers on, a stretch may answer the callout on the screen instead (D54),
  if the line is empty but for it, and if it began after that callout appeared.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Protocol

from graphkit_core.talk.controls import HEARING, IDLE, LISTENING, OFF, ON, Talk
from graphkit_core.talk.log import SpokenLog
from graphkit_core.talk.triggers import SEND

GO_WAITS = 3.0  # seconds for the last words, at most
NOTE_STAYS = 6.0
EMPTY = "Speak, or type"
CHANGED = "You changed the line: press Go"
PRESSED, SPOKEN = "pressed", "spoken"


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

    @property
    def earlier(self) -> str:
        """What was in it before the present stretch."""
        said = " ".join(self._taken)
        whole = bool(said) and self.text.endswith(said)
        return (self.text[: -len(said)] if whole else self.text).strip()

    def without(self, last: str) -> None:
        """The words at the end were no part of the text."""
        words = last.split()
        if [_bare(w) for w in self.text.split()[-len(words) :]] == [_bare(w) for w in words]:
            parts = self.text.rstrip().rsplit(None, len(words))
            self.text = parts[0] if len(parts) > len(words) else ""

    def not_meant(self) -> None:
        """The stretch is over, and it was no part of the text."""
        said = " ".join(self._taken)
        if said and self.text.endswith(said):
            self.text = self.text[: -len(said)].rstrip()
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

    def went(self, heard: str, sent: str, to: str, go: str, waited: float) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        facts = {"heard": heard, "sent": sent, "to": to, "go": go, "waited": round(waited, 2)}
        self.write({"time": now} | facts)


class Outlet(Protocol):
    """Where Go sends the line (``graphkit_core.heard.Outlet``)."""

    watchers: list[Callable[[], None]]  # called when one of these has changed
    status: str  # what became of the last one, until that is settled
    aim: str  # what Go would do now

    def send(self, text: str) -> tuple[str, str]: ...  # where it went; what to say for a while
    def dismiss(self) -> None: ...  # the person does not want to see ``status`` any more


class Answers(Protocol):
    """The callout on the screen (``graphkit_core.spoken_answers.SpokenAnswers``)."""

    asked: int  # which one it is

    # what it answered, and what to tell the person; empty: it is no answer
    def take(self, stretch: str, asked: int) -> tuple[str, str]: ...


class Capture:
    """``changed`` is called after anything here changed."""

    def __init__(self, talk: Talk, after, outlet: Outlet, answers: Answers | None = None) -> None:
        self.talk, self._after, self.outlet, self.answers = talk, after, outlet, answers
        self._hearing = IDLE
        self._begun: list[int] = []  # the callout at which each stretch going on began
        self._began = -1  # the same of the last one
        self.log: HeardLog | None = None
        self.changed: Callable[[], None] = lambda: None
        self.line = Line()
        self.note = ""  # for a moment
        self._heard: list[str] = []
        self._touched = False  # edited by hand since the last words were heard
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
        """Beside the words: why it cannot hear, or did not send."""
        return f"Cannot hear you: {self.why}" if self.why else self.note

    @property
    def hint(self) -> str:
        """In the line while it is empty: what became of the last one, else what Go would do."""
        return self.note or self.outlet.status or self.says or f"{EMPTY}. {self.outlet.aim}"

    # ---- the words ---------------------------------------------------------------------------
    def _words(self, text: str, whole: bool) -> None:
        if whole and self._answered(text):
            return
        if whole and self.talk.triggers.match(text) == SEND:
            self.line.not_meant()
            self._spoken_go()
            return
        name, before, last = self.talk.triggers.ending(text) if whole else ("", "", "")
        if name == SEND:
            self.line.ended(text)
            self.line.without(last)
            self._heard.append(before)
            self._spoken_go()
            return
        if whole:
            self.line.ended(text)
            self._heard.append(text)
            self._touched = self._touched and not text
        else:
            self.line.so_far(text)
        if text:
            self.note = ""
        self.changed()

    def _answered(self, text: str) -> bool:
        """Whether the stretch was an answer to the callout, and no part of the text."""
        if self._begun:  # else it followed the last one at once: no later callout counts
            self._began = self._begun.pop(0)
        if self.answers is None or self._going or self.line.earlier:
            return False
        to, note = self.answers.take(text, self._began)
        if not to:
            return False
        self.line.not_meant()
        if self.log is not None:
            self.log.went(text, note, to, SPOKEN, 0.0)
        self._say(note)
        self.changed()
        return True

    def _stretches(self) -> None:
        """Notes at which callout a stretch begins: one that begins before it does not answer it."""
        was, self._hearing = self._hearing, self.talk.row(LISTENING).activity
        if self._hearing == IDLE:
            self._begun.clear()
        elif self._hearing == HEARING != was and self.answers is not None:
            self._begun.append(self.answers.asked)

    def _talk_changed(self) -> None:
        self._stretches()
        if not self.talk.words_may_come:
            if self.line.tail or self.line.held:  # it broke off
                self._heard.append(joined(self.line.tail, self.line.held))
                self.line.keep()
            if self._going:
                self._go_now()
        self.changed()

    def _spoken_go(self) -> None:
        """All that was said before it is in the line already, so nothing is waited for."""
        if self.line.shown.strip() and not self._going:
            if self._touched:
                self._say(CHANGED)
            else:
                self._send_line(SPOKEN, 0.0)
        self.changed()

    def edited(self, shown: str) -> None:
        self.line.edited(shown)
        self._touched, self.note = True, ""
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
        self._send_line(PRESSED, time.monotonic() - began)

    def _send_line(self, go: str, waited: float) -> None:
        sent, heard = self.line.shown.strip(), joined(*self._heard)
        self._clear()
        if sent:
            to, note = self.outlet.send(sent)
            if self.log is not None:
                self.log.went(heard, sent, to, go, waited)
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
        self.line, self._heard, self._touched = Line(), [], False
