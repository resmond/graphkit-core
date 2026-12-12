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

A voice and a recogniser are replaceable (``speech.Voice``, ``Recogniser``). Every call here, and
every report from them, is made on the one thread that draws the window.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from graphkit_core.talk.log import SpokenLog
from graphkit_core.talk.speech import Voice
from graphkit_core.talk.text import clean, speakable

OFF, ON, ONCE = CHOICES = ("off", "on", "once")
IDLE, TALKING, HEARING, WORKING = ACTIVITIES = ("idle", "talking", "hearing", "working")
SPEAKING, LISTENING, SELECTING = ROWS = ("speaking", "listening", "selecting")
NO_VOICE, NO_RECOGNISER = "no voice yet", "no recogniser yet"


@dataclass(frozen=True)
class Row:
    """One row as it is now."""

    name: str
    choice: str = OFF
    activity: str = IDLE
    why: str = ""  # why it is not ready

    @property
    def ready(self) -> bool:
        return not self.why

    @property
    def status(self) -> str:
        """Whether it is ready, in words for the person."""
        if self.ready:
            return "ready"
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
    def stop(self) -> None: ...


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

    def heard(self, text: str) -> None:
        """One remark; empty when it was only noise."""
        if self._talk is not None:
            self._talk._heard(text)

    def unavailable(self, why: str) -> None:
        """It stopped working (the microphone went, its server went)."""
        if self._talk is not None:
            self._talk._deaf(why)

    def close(self) -> None:
        self._talk = None


@dataclass
class _Callout:
    """The open callout: as shown, and as said."""

    shown: str
    spoken: str
    due: bool  # still to be read
    read: bool = False  # at least in part
    resumed: bool = False  # it was cut off while the person spoke: not logged twice


class Talk:
    def __init__(
        self,
        voice: Voice | None = None,
        recogniser: Recogniser | None = None,
        log: SpokenLog | None = None,
    ) -> None:
        self.voice, self.recogniser, self.log = voice, recogniser, log
        self.on_heard: Callable[[str], None] = lambda text: None  # the host's: a remark
        self.last_heard = ""
        self._choice = dict.fromkeys(ROWS, OFF)
        self._hearing = IDLE  # Listening's activity
        self._callout: _Callout | None = None
        self._reading: object | None = None  # the reading going on; a new object each time
        self._ears: Ears | None = None
        self._voice_problem = self._ears_problem = ""
        self._watchers: list[Callable[[], None]] = []

    # ---- what is shown -----------------------------------------------------------------------
    def watch(self, changed: Callable[[], None]) -> None:
        """``changed()`` after anything here changed."""
        self._watchers.append(changed)

    def row(self, name: str) -> Row:
        choice = self._choice[name]
        if name == SPEAKING:
            why = NO_VOICE if self.voice is None else self.voice.available()
            return Row(name, choice, TALKING if self._reading else IDLE, why or self._voice_problem)
        if name == LISTENING:
            why = NO_RECOGNISER if self.recogniser is None else self.recogniser.available()
            return Row(name, choice, self._hearing, why or self._ears_problem)
        return Row(name, choice)

    def rows(self) -> list[Row]:
        return [self.row(name) for name in ROWS]

    def describe(self) -> dict[str, Any]:
        """For an agent, which can read this and change none of it."""
        return {r.name: r.describe() for r in self.rows()}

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
                    self._callout.due = False
            elif self._callout is not None and not self._reading:
                self._callout.due = self._callout.due or choice == ONCE or not self._callout.read
                self._read()
        elif name == LISTENING:
            self._ears_problem = ""
            if choice == OFF:
                self._stop_hearing()
            else:
                self._start_hearing()
        self._changed()

    def marked(self) -> None:
        """A click marked something, or took its mark away."""
        if self._choice[SELECTING] == ONCE:
            self.choose(SELECTING, OFF)

    def remembered(self) -> dict[str, str]:
        """What a host keeps between runs: Speaking, and never the other two. A *once* is for
        now, and leads to off."""
        return {SPEAKING: ON if self._choice[SPEAKING] == ON else OFF}

    def restore(self, kept: Mapping[str, Any]) -> None:
        if kept.get(SPEAKING) == ON:
            self.choose(SPEAKING, ON)

    # ---- the guide ---------------------------------------------------------------------------
    def callout(self, shown: str, spoken: str = "") -> None:
        """A callout opened. ``spoken``: what to say instead of what it shows."""
        self._quiet()
        words = clean(spoken) if spoken.strip() else speakable(shown)
        self._callout = _Callout(shown, words, due=self._choice[SPEAKING] != OFF)
        self._read()
        self._changed()

    def callout_gone(self) -> None:
        """It was answered, or it went."""
        if self._callout is not None:
            self._quiet()
            self._callout = None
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

    # ---- speaking ----------------------------------------------------------------------------
    def _read(self) -> None:
        """Read the open callout, if it is due and nothing stands in the way."""
        callout = self._callout
        if callout is None or not callout.due or self._reading or self._hearing == HEARING:
            return
        if self.voice is None or self.voice.available():
            return
        callout.due, callout.read = False, True
        if not callout.spoken:  # nothing that can be said
            self._once_over()
            return
        self._reading = reading = object()

        def done(problem: str = "") -> None:
            if self._reading is reading:  # else it was stopped
                self._reading = None
                self._voice_problem = problem
                callout.read = not problem
                self._once_over()
                self._changed()

        if self.log is not None and not callout.resumed:
            self.log.add(callout.shown, callout.spoken, self.voice.name, self.voice.settings)
        callout.resumed = False
        try:
            self.voice.speak(callout.spoken, done)
        except Exception as exc:  # noqa: BLE001 - shown in the row: a voice never stops a guide
            done(str(exc) or type(exc).__name__)

    def _quiet(self) -> None:
        """End the reading; a *once* is used up."""
        if self._cut():
            self._once_over()

    def _cut(self) -> bool:
        was, self._reading = self._reading, None
        if was is not None and self.voice is not None:
            self.voice.stop()
        return was is not None

    def _once_over(self) -> None:
        if self._choice[SPEAKING] == ONCE:
            self._choice[SPEAKING] = OFF

    # ---- listening ---------------------------------------------------------------------------
    def _start_hearing(self) -> None:
        if self._ears is not None or self.recogniser is None or self.recogniser.available():
            return
        self._ears = Ears(self)
        try:
            self.recogniser.start(self._ears)
        except Exception as exc:  # noqa: BLE001 - shown in the row
            self._deaf(str(exc) or type(exc).__name__)

    def _stop_hearing(self) -> None:
        ears, self._ears = self._ears, None
        if ears is not None:
            ears.close()
            self.recogniser.stop()
        self._hears(IDLE)

    def _hears(self, activity: str) -> None:
        if activity == self._hearing:
            return
        self._hearing = activity
        if activity == HEARING:
            if self._cut():  # wait for them, then read it from its start
                self._callout.due = self._callout.resumed = True
        else:
            self._read()
        self._changed()

    def _heard(self, text: str) -> None:
        text = text.strip()
        if text and self._choice[LISTENING] == ONCE:
            self._choice[LISTENING] = OFF
            self._stop_hearing()
        else:
            self._hears(IDLE)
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
        for changed in self._watchers:
            changed()
