"""Speaking, Listening and Selecting: three rows, each off, on or once (qt-graphkit D40).

The words are from the app's side. **Speaking**: the app reads an agent's callouts aloud.
**Listening**: the app hears the person. **Selecting**: the person's clicks mark things.

Each row has three separate facts, which a host shows separately (``Row``):

- its **choice**, which the person made: off, on or once;
- its **activity** now: idle, talking, hearing or working;
- whether it is **ready**, or why not (``why``). A row that is not ready keeps its choice.

The rules:

- *Speaking.* On reads every callout, also the open one if it has not been read. Once reads the
  open callout (again, if need be), or the next one, then goes off. Reading ends when the callout
  is answered or replaced, or the guide stops; a *once* that was being read is then used up.
- *Listening.* On hears until it is turned off; once hears one remark, then goes off. Only the
  person turns it on: no tool calls ``choose``, and a host registers the buttons as theirs alone
  to press. It is never remembered. With no recogniser the choice changes nothing else.
- Speaking waits while the app is *hearing* (the activity, not the choice), so it does not talk
  over the person or hear itself. The callout is then read from its start, if it is still open.
- *Selecting.* On: every click marks. Once: one click, then off. Never remembered.
- The guide's **Stop** ends the speech at once and turns Listening off. Speaking's choice stays: it
  says how the person wants callouts, and there are none until they accept another start.

**Two tiers** (D42). A callout may have a *summary* (``spoken``) and a *rest* (``spoken_more``).
With ``detail`` on *summary* only the first is read, and ``more`` (Space, or the callout's More
button) reads the rest, or stops what is being read. On *all* both are read. A question asked apart
is read only with ``questions`` on, or if it has words of its own for the ear. The rest is made
ahead of time only by a voice that costs nothing.

**Comparing voices.** ``say_again`` says the last line in another voice, and ``prefer`` writes down
that the person liked this one better than the one before.

**Held** (D59). Who pauses a walkthrough stops the voice with ``hold``, which gives the sentence it
was in; ``go_on_at`` has the next callout, the same one again, begin there. ``over`` says when a
callout has been said, or that nobody says it.

Which voice speaks is ``speaker.Speaker``'s. A recogniser is replaceable too (``Recogniser``).
Every call here, and every report from them, is made on the one thread that draws the window.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from graphkit_core.cues import Cue, CueRun
from graphkit_core.talk.emphasis import Lit
from graphkit_core.talk.log import Preferences, SpokenLog
from graphkit_core.talk.speaker import MAKING, NO_VOICE, Line, Speaker
from graphkit_core.talk.speech import PACES, Voice
from graphkit_core.talk.text import clean, speakable
from graphkit_core.talk.triggers import Triggers

OFF, ON, ONCE = CHOICES = ("off", "on", "once")
IDLE, TALKING, HEARING, WORKING = ACTIVITIES = ("idle", "talking", "hearing", "working")
SPEAKING, LISTENING, SELECTING = ROWS = ("speaking", "listening", "selecting")


def speaks_at_start(extra: Mapping[str, Any]) -> bool:
    """The hand-written setting ``speak_at_start`` (from ``Settings.extra``): Speaking is on at
    every start unless it is ``false``, which keeps the last run's choice instead."""
    return extra.get("speak_at_start", True) is not False


SUMMARY, ALL = DETAILS = ("summary", "all")
MORE, STOP_READING = "more", "stop"
NO_RECOGNISER = "no recogniser yet"


@dataclass(frozen=True)
class Row:
    """One row as it is now."""

    name: str
    choice: str = OFF
    activity: str = IDLE
    why: str = ""  # why it is not ready
    note: str = ""  # which voice speaks
    because: str = ""  # why not the first one

    @property
    def ready(self) -> bool:
        return not self.why

    @property
    def status(self) -> str:
        """Whether it is ready, in words for the person."""
        if self.ready:
            return ". ".join(x for x in (self.note or "ready", self.because) if x)
        return self.why if self.why in (NO_VOICE, NO_RECOGNISER) else f"not connected: {self.why}"

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"choice": self.choice, "activity": self.activity}
        if self.why:
            out["not_ready"] = self.why
        return out


class Recogniser(Protocol):
    """What Listening needs of a speech recogniser. It opens the microphone in ``start``, and
    only there; after ``stop`` it is closed. It reports to the ``Ears`` it was given."""

    name: str

    def available(self) -> str: ...  # "" when it can hear, else why not; quick, opens nothing
    def start(self, ears: Ears) -> None: ...
    def stop(self) -> bool: ...  # whether words already said are still to come; then ``over``


class WordByWord(Recogniser, Protocol):
    """One that also reports words while they are said (``Ears.so_far``, D51)."""

    def cut(self, then: Callable[[], None]) -> None: ...  # when all until now was reported
    def drop(self) -> None: ...  # what was said until now is not wanted


class Ears:
    """Where a recogniser reports, for one ``start``. Closed, it ignores what comes late."""

    def __init__(self, talk: Talk) -> None:
        self._talk: Talk | None = talk

    def hearing(self) -> None:
        """The person is speaking."""
        if self._talk is not None:
            self._talk._hears(HEARING)

    def working(self) -> None:
        """They finished; the words are being worked out."""
        if self._talk is not None:
            self._talk._hears(WORKING)

    def so_far(self, text: str) -> None:
        """The words of the present remark until now; they may change."""
        if self._talk is not None:
            self._talk.on_words(text, False)

    def heard(self, text: str, then: str = IDLE) -> None:
        """One remark; empty when it was only noise. ``then``: what goes on now."""
        if self._talk is not None:
            self._talk._heard(text, then)

    def app_speaks(self) -> bool:
        """The app is talking: what the microphone has now is not the person."""
        return self._talk is not None and self._talk.sounds

    def over(self) -> None:
        """After ``stop``: the last words were reported."""
        if self._talk is not None:
            self._talk._over(self)

    def unavailable(self, why: str) -> None:
        """It stopped working (the microphone went, its server went)."""
        if self._talk is not None:
            self._talk._deaf(why)

    def close(self) -> None:
        self._talk = None


COMING, MAKING_IT, SAYING, SAID, SILENT = "coming", "making", "saying", "said", "silent"


@dataclass(frozen=True)
class Aloud:
    """The words for the ear, for someone who follows along (``Talk.aloud``). ``state``: coming (its
    callout opens in a moment), being made, being said, said, or silent (Speaking is off)."""

    state: str
    text: str
    rest: str = ""  # what More would go on with
    lit: tuple[Lit, ...] = ()  # the parts of ``text`` that stand out now, and how much (D99)
    loud: float = 0.0  # how loud the voice is now, 0 to 1 (D102)
    asks: bool = False  # it is the question, not what explains it (D103)


@dataclass(frozen=True)
class Place:
    """Where a callout's words were held: which of its lines, and the character where the sentence
    begins. Beyond the last line: all was said."""

    line: int
    since: int = 0


def sentence_at(text: str, at: int) -> int:
    """Where the sentence begins that the character ``at`` is in."""
    starts = [m.end() for m in re.finditer(r"[.!?…][\"')\]”’»]*\s+", text)]
    return max((s for s in starts if s <= at), default=0)


@dataclass
class _Callout:
    """The open callout: as shown, and as said."""

    shown: str
    summary: Line
    more: Line | None = None
    question: Line | None = None
    due: tuple[Line, ...] = ()  # still to be read
    read: bool = False  # at least in part
    allowed: bool = False  # the person wants to hear it, so its rest is offered
    resumed: bool = False  # it was cut off while the person spoke: not logged twice
    since: int = 0  # the character the first due line begins at


@dataclass
class _Reading:
    """Lines being read, one after the other; a new object each time."""

    lines: list[Line]
    left: list[Line] = field(default_factory=list)
    shown: str = ""
    resumed: bool = False
    again: str = ""  # in this voice only, to compare
    since: int = 0  # the character its first line begins at

    def holds(self, line: Line) -> bool:
        """Whether ``line`` is being read or comes later."""
        now = len(self.lines) - len(self.left) - 1
        return any(x is line for x in self.lines[max(now, 0) :])


class Talk:
    def __init__(
        self,
        voice: Voice | None = None,
        recogniser: Recogniser | None = None,
        log: SpokenLog | None = None,
        preferences: Preferences | None = None,
    ) -> None:
        self.speaker = Speaker(voice)
        self.speaker.changed = self._changed
        self.recogniser, self.log, self.preferences = recogniser, log, preferences
        self.on_heard: Callable[[str], None] = lambda text: None  # the host's: a remark
        # the same word by word: the remark until now, and whether it is whole (it may be empty)
        self.on_words: Callable[[str, bool], None] = lambda text, whole: None
        self.last_heard = ""
        self._choice = dict.fromkeys(ROWS, OFF)
        self._hearing = IDLE  # Listening's activity
        self._callout: _Callout | None = None
        self._coming: _Callout | None = None  # its pointer is on the way
        self._place: Place | None = None  # where the next callout's words go on
        self._reading: _Reading | None = None  # the reading going on
        self.detail = SUMMARY
        self.triggers = Triggers()  # words that act when said alone (D52)
        self.questions = False  # whether a question asked apart is read too
        self.last: tuple[Line, str, str] | None = None  # the last line said, by whom, as shown
        self.pair: tuple[str, str] | None = None  # two voices heard with it: before, now
        self._ears: Ears | None = None
        self._last_ears: Ears | None = None  # the microphone is closed, its last words come
        self._voice_problem = self._ears_problem = ""
        self._watchers: list[Callable[[], None]] = []
        self.cues: CueRun | None = None  # what lights up while it is said (D53): the guide's

    @property
    def voice(self) -> Voice | None:
        """This computer's own."""
        return self.speaker.own

    @voice.setter
    def voice(self, voice: Voice | None) -> None:
        self.speaker.own = voice

    # ---- what is shown -----------------------------------------------------------------------
    def watch(self, changed: Callable[[], None]) -> None:
        """``changed()`` after anything here changed."""
        self._watchers.append(changed)

    def unwatch(self, changed: Callable[[], None]) -> None:
        if changed in self._watchers:
            self._watchers.remove(changed)

    def row(self, name: str) -> Row:
        choice = self._choice[name]
        if name == SPEAKING:
            why = self.speaker.available() or self._voice_problem
            making = self.speaker.state == MAKING
            activity = IDLE if self._reading is None else WORKING if making else TALKING
            return Row(name, choice, activity, why, self.speaker.note, self.speaker.because)
        if name == LISTENING:
            why = NO_RECOGNISER if self.recogniser is None else self.recogniser.available()
            return Row(name, choice, self._hearing, why or self._ears_problem)
        return Row(name, choice)

    def rows(self) -> list[Row]:
        return [self.row(name) for name in ROWS]

    def short(self) -> list[tuple[str, str]]:
        """What is on, in a few words, for a panel that rests (D48): (activity, words) each.
        Speaking and Listening always; Selecting only while a click would mark something."""
        out = []
        for row in self.rows():
            if row.name == SELECTING and row.choice == OFF:
                continue
            title, says = row.name.capitalize(), row.choice
            if row.activity == TALKING:
                says = f"now, {row.note}" if row.note else "now"
            elif row.activity != IDLE:
                says = row.activity
            elif row.choice != OFF and not row.ready:
                says = "on, not ready"
            out.append((row.activity, f"{title} {says}"))
        return out

    @property
    def sounds(self) -> bool:
        return self._reading is not None and self.speaker.state != MAKING

    @property
    def listens(self) -> bool:
        """The microphone is open."""
        return self._ears is not None

    @property
    def words_may_come(self) -> bool:
        return self._ears is not None or self._last_ears is not None

    def aloud(self) -> Aloud | None:
        """What is being said, or is about to be (None: no callout is open or coming)."""
        c, reading = self._callout or self._coming, self._reading
        if reading is not None:
            line = reading.lines[len(reading.lines) - len(reading.left) - 1]
            state = SAYING if self.row(SPEAKING).activity == TALKING else MAKING_IT
            rest = c.more.text if c and c.more and c.more is not line else ""
            asks = c is not None and line is c.question
            return Aloud(state, line.text, rest, self.speaker.lit(), self.speaker.loud(), asks)
        if c is None:
            return None
        state = COMING if c is self._coming else SAID if c.read else SILENT
        if not c.allowed:
            state = SILENT
        return Aloud(state, c.summary.text, c.more.text if c.more else "")

    def own_words(self, shown: str) -> str | None:
        """What the callout that shows ``shown`` says in the voice's own words, for a box that lets
        them glide along (qt-graphkit D101). Empty: it shows its text, as nobody reads it, or no
        words of its own were written for the voice. None: another callout is open or coming, or
        none. While the voice asks the question it is still what was explained (D103)."""
        c, aloud = self._callout or self._coming, self.aloud()
        if c is None or aloud is None or c.shown != shown:
            return None
        if not c.summary.written or aloud.state == SILENT:
            return ""
        return c.summary.text if aloud.asks else aloud.text

    def describe(self) -> dict[str, Any]:
        """For an agent, which can read this and change none of it."""
        out = {r.name: r.describe() for r in self.rows()}
        out[SPEAKING]["detail"] = self.detail
        return out

    # ---- the person --------------------------------------------------------------------------
    def choose(self, name: str, choice: str) -> None:
        """The person pressed a button. No tool calls this."""
        if name not in ROWS or choice not in CHOICES:
            raise ValueError(f"{name}: {choice}")
        self._choice[name] = choice
        if name == SPEAKING:
            self._voice_problem = ""  # try again
            if choice == OFF:
                self._quiet()
                if self._callout is not None:
                    self._callout.due, self._callout.allowed = (), False
            elif (c := self._callout) is not None:
                c.allowed = True
                if self._reading is None:
                    if not c.due and (choice == ONCE or not c.read):
                        c.due = self._parts(c)
                    self._read()
        elif name == LISTENING:
            self._ears_problem = ""
            if choice == OFF:
                self._stop_hearing(last_words=True)
            else:
                self._start_hearing()
        self._changed()

    def marked(self) -> None:
        """A click marked something, or took its mark away."""
        if self._choice[SELECTING] == ONCE:
            self.choose(SELECTING, OFF)

    def set_pace(self, pace: float) -> None:
        """Of every voice, from the next line on."""
        low, high = PACES
        self.speaker.pace = min(max(float(pace), low), high)
        self._changed()

    def set_detail(self, detail: str) -> None:
        if detail not in DETAILS:
            raise ValueError(f"detail: {detail}")
        self.detail = detail
        self._changed()

    def set_questions(self, on: bool) -> None:
        self.questions = bool(on)
        self._changed()

    def set_trigger(self, name: str, on: bool | None = None, phrase: str | None = None) -> bool:
        """The person's switch and word. No tool calls this."""
        done = self.triggers.set(name, on, phrase)
        self._changed()
        return done

    def set_voice(self, name: str) -> None:
        """The person's pick of who speaks first, from the next line on."""
        self.speaker.picked, self.speaker.note, self.speaker.because = name, "", ""
        self._voice_problem = ""
        self._changed()

    def remembered(self) -> dict[str, Any]:
        """What a host keeps between runs: Speaking and how it speaks, the trigger words, and
        never the other two choices. A *once* is for now, and leads to off."""
        return {
            SPEAKING: ON if self._choice[SPEAKING] == ON else OFF,
            "pace": self.speaker.pace,
            "detail": self.detail,
            "questions": self.questions,
            "voice": self.speaker.picked,
            "triggers": self.triggers.remembered(),
        }

    def restore(self, kept: Mapping[str, Any], speak_at_start: bool = False) -> None:
        """What is not usable is left as it is. With ``speak_at_start`` Speaking starts on
        whatever was kept (see ``speaks_at_start``); without it, as it was left."""
        pace = kept.get("pace")
        if isinstance(pace, int | float) and not isinstance(pace, bool):
            self.set_pace(pace)
        if kept.get("detail") in DETAILS:
            self.detail = kept["detail"]
        self.questions = kept.get("questions") is True
        if isinstance(kept.get("voice"), str):
            self.speaker.picked = kept["voice"]
        self.triggers.restore(kept.get("triggers"))
        if speak_at_start or kept.get(SPEAKING) == ON:
            self.choose(SPEAKING, ON)

    # ---- the rest of a callout -----------------------------------------------------------------
    def more_now(self) -> str:
        """What Space and the callout's button do now: ``more`` (read the rest), ``stop`` (stop
        reading it), or nothing (empty)."""
        c = self._callout
        if c is None or c.more is None or not c.allowed or self.speaker.available():
            return ""
        return STOP_READING if self._reading and self._reading.holds(c.more) else MORE

    def more(self) -> None:
        """The person asks for the rest of the open callout, or stops it. While the summary is
        being read, the rest follows it."""
        now, c = self.more_now(), self._callout
        if now == STOP_READING:
            self._quiet()
        elif now == MORE and self._reading is not None and not self._reading.again:
            self.speaker.prepare(c.more)
            self._reading.lines.append(c.more)
            self._reading.left.append(c.more)
        elif now == MORE:
            self._quiet()
            c.due = (c.more,)
            self._read()
        if now:
            self._changed()

    # ---- comparing voices ----------------------------------------------------------------------
    def say_again(self, voice: str) -> None:
        """The last line once more, in ``voice`` and no other. Also with Speaking off: the person
        asked for it."""
        if self.last is None or self._hearing == HEARING or voice not in self.speaker.names():
            return
        self._quiet()
        line, _, shown = self.last
        self._start(_Reading([line], [line], shown, again=voice))
        self._changed()

    def prefer(self) -> str:
        """The person likes the voice they heard last better than the one before, for this line.
        The name of that voice; empty when there was nothing to compare."""
        if self.pair is None or self.last is None:
            return ""
        pair, self.pair = self.pair, None
        kept = self.preferences is not None and self.preferences.add(
            self.last[0].text, pair, pair[1]
        )
        self._changed()
        return self.speaker.title(pair[1]) if kept else ""

    # ---- the guide ---------------------------------------------------------------------------
    def _said(
        self, shown: str, spoken: str, spoken_more: str, question: str, asked: str = ""
    ) -> _Callout:
        """``asked``: the question's own words for the ear."""
        words = clean(spoken)
        c = _Callout(shown, Line(words, True) if words else Line(speakable(shown)))
        if words := clean(spoken_more):
            c.more = Line(words, True)
        if words := clean(asked):
            c.question = Line(words, True)
        elif words := speakable(question):
            c.question = Line(words)
        c.allowed = self._choice[SPEAKING] != OFF
        return c

    def lines(
        self,
        shown: str,
        spoken: str = "",
        spoken_more: str = "",
        question: str = "",
        spoken_question: str = "",
    ) -> list[Line]:
        """All that may be said of a callout, the rest included, as it would be said."""
        c = self._said(shown, spoken, spoken_more, question, spoken_question)
        return [x for x in (c.summary, c.more, self._asks(c)) if x is not None and x.text]

    def _asks(self, c: _Callout) -> Line | None:
        """The question, if it is read: its own words for the ear always are (D103)."""
        return c.question if c.question and (self.questions or c.question.written) else None

    def _parts(self, c: _Callout) -> tuple[Line, ...]:
        """What is read of a callout without being asked for."""
        more = c.more if self.detail == ALL else None
        return tuple(x for x in (c.summary, more, self._asks(c)) if x is not None and x.text)

    def _prepare(self, c: _Callout) -> None:
        for line in self._parts(c):
            self.speaker.prepare(line)
        if c.more is not None and self.detail == SUMMARY and not self.speaker.costs(c.more):
            self.speaker.prepare(c.more)

    def coming(
        self,
        shown: str,
        spoken: str = "",
        spoken_more: str = "",
        question: str = "",
        spoken_question: str = "",
    ) -> None:
        """A callout will open when the pointer arrives: its recordings are made from now on."""
        c = self._coming = self._said(shown, spoken, spoken_more, question, spoken_question)
        if c.allowed:
            self._prepare(c)
        self._changed()

    def not_coming(self) -> None:
        """The pointer does not arrive there after all."""
        if self._coming is not None:
            self._coming = None
            self._changed()

    def callout(
        self,
        shown: str,
        spoken: str = "",
        spoken_more: str = "",
        question: str = "",
        cues: Sequence[Cue] = (),
        spoken_question: str = "",
    ) -> None:
        """A callout opened. ``spoken``: what to say instead of what it shows; ``spoken_more``: the
        rest of it; ``question``: shown apart; ``cues``: what lights up at which words;
        ``spoken_question``: the question for the ear, read after the rest."""
        self._quiet()
        self._coming = None
        c = self._callout = self._said(shown, spoken, spoken_more, question, spoken_question)
        if c.allowed:
            c.due = self._parts(c)
            self._prepare(c)
        if self.cues is not None:
            self.cues.open(cues, (c.summary.text, c.more.text if c.more else ""))
        self._go_to_place(c)
        self._read()
        if not c.allowed or self.speaker.available():
            self._cues_unsaid()
        self._changed()

    def _go_to_place(self, c: _Callout) -> None:
        place, self._place = self._place, None
        if place is None or not c.due:
            return
        before, c.due = c.due[: place.line], c.due[place.line :]
        if self.cues is not None:
            for line in before:
                self.cues.skip(line.text)
        c.resumed = True
        if c.due:
            c.since = min(place.since, len(c.due[0].text))
        else:
            c.read = True

    def hold(self) -> Place | None:
        """The voice stops at once; the callout and what is lit stay. Where it was: None if nothing
        of it was begun, or nobody says it."""
        c, was = self._callout, self._reading
        if c is None or not c.allowed or (was is not None and was.again):
            self._cut()
            return None
        if was is None:
            c.due = ()
            if self.cues is not None:
                self.cues.halt()
            return Place(len(self._parts(c))) if c.read else None
        line = was.lines[len(was.lines) - len(was.left) - 1]
        at = sentence_at(line.text, self.speaker.place()) if self.sounds else 0
        self._cut()
        c.due = ()
        self._changed()
        parts = self._parts(c)
        return next((Place(i, at) for i, x in enumerate(parts) if x is line), Place(len(parts)))

    def go_on_at(self, place: Place | None) -> None:
        """The next callout is the one that was held: its words begin at ``place``."""
        self._place = place

    @property
    def over(self) -> str:
        """``said``: the open callout has been read; ``silent``: nobody reads it. Empty while it is
        being read or will be, while the person speaks, and when none is open."""
        c = self._callout
        if c is None or self._reading is not None or self._hearing == HEARING:
            return ""
        if c.allowed and c.read and not c.due:
            return SAID
        return SILENT

    def callout_gone(self) -> None:
        """It was answered, or it went."""
        if self._callout is not None:
            self._quiet()
            self._callout = None
            if self.cues is not None:
                self.cues.over()
            self._changed()

    def stopped(self) -> None:
        """The person's Stop on the guide."""
        self.callout_gone()
        if self._choice[LISTENING] != OFF:
            self.choose(LISTENING, OFF)

    def close(self) -> None:
        """The window closes: nothing is said or heard any more."""
        self.callout_gone()
        self._stop_hearing()
        self._quiet()
        self.speaker.close()

    # ---- speaking ----------------------------------------------------------------------------
    def _read(self) -> None:
        """Read what is due of the open callout, if nothing stands in the way."""
        c = self._callout
        if c is None or not c.due or self._reading or self._hearing == HEARING:
            if c is not None and c.allowed and not c.due and not c.read and not self._reading:
                c.read = True  # nothing in it can be said
                self._once_over()
            return
        if self.speaker.available():
            return
        lines, c.due, c.read = list(c.due), (), True
        reading = _Reading(lines, list(lines), c.shown, c.resumed, since=c.since)
        c.resumed, c.since = False, 0
        self._start(reading)

    def _start(self, reading: _Reading) -> None:
        self._reading, self._voice_problem = reading, ""
        self._next_line(reading)

    def _next_line(self, reading: _Reading) -> None:
        if not reading.left:
            self._reading = None
            if not reading.again:
                self._once_over()
            self._changed()
            return
        line = reading.left.pop(0)
        since, reading.since = reading.since, 0

        def began(voice: str, name: str, settings: Mapping[str, Any]) -> None:
            if self._reading is not reading:
                return
            if self.log is not None and not reading.resumed:
                self.log.add(reading.shown, line.text, name, settings)
            if self.cues is not None:
                late, moment = self.speaker.delay, self.speaker.moment
                self.cues.begin(line.text, lambda place: moment(place) + late)
            before = self.last
            self.last = (line, voice, reading.shown)
            if not reading.again:
                self.pair = None
            elif before is not None and before[1] != voice:
                self.pair = (before[1], voice)

        def done(problem: str = "") -> None:
            if self._reading is not reading:  # it was stopped
                return
            if not problem:
                if self.cues is not None:
                    self.cues.said()
                self._next_line(reading)
                return
            self._reading = None
            if reading.again:  # only this voice cannot; the others still may
                self.speaker.note = ""
                self.speaker.because = f"{self.speaker.title(reading.again)} {problem}"
            else:
                self._voice_problem = problem
                if self._callout is not None:
                    self._callout.read = False
                    self._cues_unsaid()
                self._once_over()
            self._changed()

        self.speaker.speak(line, done, began, reading.again, since)

    def _quiet(self) -> None:
        """End the reading; a *once* is used up."""
        was = self._reading
        if self._cut() and not was.again:
            self._once_over()

    def _cut(self) -> bool:
        was, self._reading = self._reading, None
        if was is not None:
            self.speaker.stop()
            if self.cues is not None:
                self.cues.halt()
        return was is not None

    def _cues_unsaid(self) -> None:
        """Nobody speaks: the cues come at reading pace, those of the rest too (no More then)."""
        if self.cues is not None:
            self.cues.read(self.speaker.pace)

    def _once_over(self) -> None:
        if self._choice[SPEAKING] == ONCE:
            self._choice[SPEAKING] = OFF

    # ---- listening ---------------------------------------------------------------------------
    def _start_hearing(self) -> None:
        if self._ears is not None or self.recogniser is None or self.recogniser.available():
            return
        self._no_last_words()
        self._ears = Ears(self)
        try:
            self.recogniser.start(self._ears)
        except Exception as exc:  # noqa: BLE001 - shown in the row
            self._deaf(str(exc) or type(exc).__name__)

    def _stop_hearing(self, last_words: bool = False) -> None:
        """Close the microphone. ``last_words``: what was already said is still wanted."""
        ears, self._ears = self._ears, None
        if not last_words:
            self._no_last_words()
        if ears is not None:
            if not last_words:
                ears.close()
            if self.recogniser.stop() and last_words:
                self._last_ears = ears
            else:
                ears.close()
        self._hears(WORKING if self._last_ears is not None else IDLE)

    def _no_last_words(self) -> None:
        ears, self._last_ears = self._last_ears, None
        if ears is not None:
            ears.close()

    def _over(self, ears: Ears) -> None:
        if ears is self._last_ears:
            self._no_last_words()
            self._hears(IDLE)
            self._changed()

    def cut_words(self, then: Callable[[], None]) -> None:
        """The person is done with a remark, before a pause: ``then()`` once all of it was
        reported."""
        if self.words_may_come and hasattr(self.recogniser, "cut"):
            self.recogniser.cut(then)
        else:
            then()

    def drop_words(self) -> None:
        """What was said until now is not wanted."""
        if self.words_may_come and hasattr(self.recogniser, "drop"):
            self.recogniser.drop()
            self._hears(IDLE)

    def _hears(self, activity: str) -> None:
        if activity == self._hearing:
            return
        self._hearing = activity
        if activity == HEARING:
            was = self._reading
            if self._cut() and not was.again and self._callout is not None:
                # wait for them, then read it from its start
                self._callout.due, self._callout.resumed = tuple(was.lines), True
        else:
            self._read()
        self._changed()

    def _heard(self, text: str, then: str = IDLE) -> None:
        text = text.strip()
        self.on_words(text, True)
        if text and self._choice[LISTENING] == ONCE:
            self._choice[LISTENING] = OFF
            self._stop_hearing()
        else:
            self._hears(then)
        if text:
            self.last_heard = text
            self.on_heard(text)
        self._changed()

    def _deaf(self, why: str) -> None:
        """It never starts by itself again: the person chooses anew."""
        self._stop_hearing()
        self._ears_problem = why
        self._changed()

    def _changed(self) -> None:
        for changed in list(self._watchers):
            changed()
