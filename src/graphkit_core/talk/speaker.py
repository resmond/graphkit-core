"""Which voice says a line (qt-graphkit D42): the voices of the settings in their order, and this
computer's own last.

For each line, from the first voice on:

- a **recording** of it is played if there is one, and nothing is sent;
- a voice that **may not have the line** is passed over. A ``remote`` voice is given only text that
  an agent wrote to be spoken (``Line.written``), never text made from a callout, a question, a
  comment or code. The check is made where the request is (``_request``), the only place there is;
- a voice that is missing, over its limit, too slow or fails is passed over too.

``note`` says which voice speaks, and ``because`` why not the first. What a slow voice is still
making is kept for the next time.

Recordings are made on threads; their end is looked for with the host's timer (``after``), so every
call from here is made on the window's thread.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.talk import making
from graphkit_core.talk.emphasis import EASE, Lit, alone, emphasis
from graphkit_core.talk.loudness import level_at, loudness
from graphkit_core.talk.players import Player
from graphkit_core.talk.recordings import Recording, Recordings
from graphkit_core.talk.speech import PACES, Voice, rate_of
from graphkit_core.talk.timing import Stretch, by_word, moments, seconds_of, stretches
from graphkit_core.talk.voices import COMPUTER, COMPUTER_TITLE, VoiceConfig

TICK = 0.05  # s between looks at whether a recording is made
PLAYER_STARTS = 0.12  # s until a player that was started sounds (measured, D53)
FRESH = 10  # s a failure counts for the line it was made ahead for, so it is not sent twice
AT_ONCE = 3  # recordings one voice makes at the same time
NO_VOICE = "no voice yet"
SPEAKS = 0.5  # how loud a voice is of which only is known that it speaks
QUIET, MAKING, SOUNDING = "quiet", "making", "sounding"
READY, BUSY, OWN = "ready", "busy", "own"  # of a recording made ahead, with MAKING

Began = Callable[[str, str, Mapping[str, Any]], None]  # its id, its name in the log, settings


@dataclass(frozen=True)
class Line:
    """Something to say. ``written``: an agent wrote it to be spoken, so a remote voice may have
    it; text made from something else (a callout, a question) is not."""

    text: str
    written: bool = False


@dataclass
class _Making:
    """One recording being made."""

    ended: threading.Event = field(default_factory=threading.Event)
    got: Recording | None = None
    why: str = ""
    at: float = 0.0  # when it ended


@dataclass
class _Job:
    """One line being said, by whichever voice can."""

    line: Line
    left: list[str]
    done: Callable[[str], None]
    began: Began
    skipped: list[tuple[str, str]] = field(default_factory=list)  # title, why
    by: str = ""  # the voice that sounds
    since: int = 0  # the character of the line to begin at


def _from(moment: Callable[[int], float], since: int) -> Callable[[int], float]:
    """The same moments for who begins at the character ``since``; what is before it is past."""
    return (lambda place: moment(place) - moment(since)) if since else moment


class Speaker:
    def __init__(self, own: Voice | None = None) -> None:
        self.own = own
        self.voices: dict[str, VoiceConfig] = {}
        self.order: tuple[str, ...] = ()
        self.picked = ""  # the person's choice of who goes first; "": as in the settings
        self.pace = 1.0
        self.state = QUIET
        self.note = self.because = ""
        self.changed: Callable[[], None] = lambda: None
        self.after: Callable[[float, Callable[[], None]], Any] | None = None
        self.library: Recordings | None = None
        self.player: Player | None = None
        # of the line that sounds: for a place in its text, the second it is said (D53)
        self.moment: Callable[[int], float] = lambda place: 0.0
        self.delay = 0.0  # s until what is played is heard: a wireless loudspeaker's (D98)
        self.clock: Callable[[], float] = time.monotonic
        self._stretches: tuple[Stretch, ...] = ()  # of the line that sounds, for the eye
        self._by_word = False  # those are words, not sentences
        self._skipped = 0.0  # how far into the line it began
        self._loud: tuple[float, ...] = ()  # how loud its recording is, step by step (D102)
        self._paced = 1.0  # seconds of the recording in a second
        self._starts = 0.0  # what the player needs before it sounds
        self._sounded = 0.0  # when it began
        self._job: _Job | None = None
        self._making: dict[tuple[str, str], _Making] = {}
        self._closing = threading.Event()

    def connect(
        self,
        after: Callable[[float, Callable[[], None]], Any],
        library: Recordings,
        player: Player,
    ) -> None:
        """What the voices of the settings need; without it only the computer's own speaks."""
        self.after, self.library, self.player = after, library, player

    def set_voices(self, voices: Mapping[str, VoiceConfig], order: Sequence[str]) -> None:
        """From the settings. This computer's voice is always there, and always the last."""
        self.voices = {n: v for n, v in voices.items() if n != COMPUTER}
        self.order = tuple(n for n in order if n in self.voices)
        self.note = self.because = ""

    # ---- who ---------------------------------------------------------------------------------
    def title(self, name: str) -> str:
        return COMPUTER_TITLE if name == COMPUTER else self.voices[name].title

    def names(self) -> list[str]:
        """Every voice, those in the order first, this computer's last."""
        return [*self.order, *(n for n in self.voices if n not in self.order), COMPUTER]

    @property
    def first(self) -> str:
        """The voice that is asked first."""
        known = self.picked in self.voices or self.picked == COMPUTER
        return self.picked if known else (*self.order, COMPUTER)[0]

    def chain(self) -> list[str]:
        """Who is tried, in order: the first voice, then those after it in the settings' order (the
        whole order for a voice that is not in it), then this computer's."""
        first = self.first
        if first == COMPUTER:
            return [COMPUTER]
        at = self.order.index(first) + 1 if first in self.order else 0
        return [first, *self.order[at:], COMPUTER]

    def who(self) -> str:
        """The name, for a person, of the voice that speaks now, or that would be the first to:
        "Ada (local)" is Ada. Empty: this computer's own, which has none."""
        by = (self._job.by if self._job is not None else "") or self.first
        return "" if by == COMPUTER else self.title(by).partition(" (")[0].strip()

    def available(self) -> str:
        """Empty when some voice can speak, else why none can."""
        own = NO_VOICE if self.own is None else self.own.available()
        if (
            own
            and self._can_play()
            and any(not self.voices[n].missing() for n in self.chain() if n != COMPUTER)
        ):
            return ""
        return own

    def _can_play(self) -> bool:
        return self.player is not None and not self.player.available()

    # ---- ahead of time -------------------------------------------------------------------------
    def prepare(self, line: Line) -> None:
        """Start making the recording now, if the voice that would say the line needs one."""
        if not line.text:
            return
        for name in self.chain():
            if name == COMPUTER:
                return
            voice = self.voices[name]
            if self._recorded(voice, line) is not None or not self._request(voice, line)[1]:
                return

    def make_ahead(self, line: Line, failed: set[tuple[str, str]]) -> str:
        """Ask for the recording of ``line`` if it is missing, and say how it stands: READY, MAKING,
        BUSY (ask again later), or OWN (this computer's voice will say it, without a recording).
        Call it until it is ready. ``failed``: the caller's, so that no voice is asked twice."""
        for name in self.chain():
            if name == COMPUTER:
                break
            voice, key = self.voices[name], (name, line.text)
            if self._recorded(voice, line) is not None:
                return READY
            if key in failed:
                continue
            if (doing := self._making.get(key)) is None:
                if self._refusal(voice, line):
                    continue
                if sum(k[0] == name and not m.ended.is_set() for k, m in self._making.items()) >= (
                    AT_ONCE - 1
                ):
                    return BUSY  # one is kept free for a line that is to be said now
                doing, _why = self._request(voice, line)
            if doing is not None and not doing.ended.is_set():
                return MAKING
            if doing is not None and doing.got is not None:
                return READY
            failed.add(key)
        return OWN

    def why_not(self, line: Line) -> str:
        """Why the voice that is asked first has no recording of ``line`` ("": it has one)."""
        if (name := self.first) == COMPUTER:
            return "no voice of the settings is asked"
        voice = self.voices[name]
        if self._recorded(voice, line) is not None:
            return ""
        doing = self._making.get((name, line.text))
        why = doing.why if doing is not None else ""
        return f"{voice.title} {why or self._refusal(voice, line) or 'has not made it'}"

    def recording(self, line: Line) -> Recording | None:
        """The one the voice that is asked first has made of ``line``."""
        voice = self.voices.get(self.first)
        return self._recorded(voice, line) if voice is not None else None

    def costs(self, line: Line) -> bool:
        """Whether a voice that costs money would be asked for the line first."""
        for name in self.chain():
            if name == COMPUTER:
                return False
            voice = self.voices[name]
            if self._recorded(voice, line) is not None:
                return False
            if not self._refusal(voice, line):
                return voice.paid
        return False

    # ---- saying it -----------------------------------------------------------------------------
    def speak(
        self,
        line: Line,
        done: Callable[[str], None],
        began: Began | None = None,
        only: str = "",
        since: int = 0,
    ) -> None:
        """Say ``line``, and return at once. ``began`` when a voice begins; ``done(problem)`` when
        it has ended by itself, not after ``stop``. ``only``: this voice and no other. ``since``:
        the character to begin at; what cannot begin there begins at the start."""
        self.stop()
        chain = [only] if only else self.chain()
        self._job = _Job(line, chain, done, began or (lambda *_: None), since=since)
        self._next(self._job)

    def place(self) -> int:
        """The character of the line that sounds which is being said now; 0 before it sounds."""
        if self._job is None or not self._job.by:
            return 0
        gone, text = self.clock() - self._sounded - self.delay, self._job.line.text
        return next((p for p in range(len(text), 0, -1) if self.moment(p) <= gone), 0)

    def lit(self) -> tuple[Lit, ...]:
        """What stands out of the line now, for the eye: a few words around the one that is heard,
        or a sentence where the voice does not tell when its words are said. Nothing while none
        sounds."""
        if self._job is None or not self._job.by:
            return ()
        late, now = self.delay + self._starts, self._now()
        since = [s for s in self._stretches if s.end > self._job.since]
        if not self._by_word:
            return alone(since, now)
        return emphasis(since, now, first=self._skipped - late + EASE / 2)

    def _now(self) -> float:
        """The second of the line that is heard."""
        return self.clock() - self._sounded - self.delay - self._starts + self._skipped

    def loud(self) -> float:
        """How loud the voice is that is heard now, from 0 to 1 (qt-graphkit D102). For a voice
        without a recording that can be looked at only that it speaks."""
        if self._job is None or not self._job.by:
            return 0.0
        now = self._now()
        if self._loud:
            return level_at(self._loud, now * self._paced)
        return SPEAKS if now >= 0 else 0.0

    def stop(self) -> None:
        """At once, and only what we say. A recording being made is still kept."""
        job, self._job = self._job, None
        if job is None:
            return
        if job.by == COMPUTER:
            self.own.stop()
        elif job.by:
            self.player.stop()
        self.state = QUIET

    def close(self) -> None:
        self.stop()
        self._closing.set()
        if self.library is not None:
            self.library.close()

    def _next(self, job: _Job, why: str = "", name: str = "") -> None:
        """The next voice, ``why`` the last one (``name``) did not say it."""
        if job is not self._job:
            return
        if why:
            job.skipped.append((self.title(name), why))
        while job.left:
            name = job.left.pop(0)
            try:
                why = self._own(job) if name == COMPUTER else self._made(job, self.voices[name])
            except Exception as exc:  # noqa: BLE001 - shown in the row: a voice never stops a guide
                why = str(exc) or type(exc).__name__
            if not why or job is not self._job:
                return
            job.skipped.append((self.title(name), why))
        self._job, self.state = None, QUIET
        alone = len(job.skipped) == 1
        self.note = self.because = ""
        job.done(job.skipped[0][1] if alone else "; ".join(f"{t} {w}" for t, w in job.skipped))

    def _ended(self, job: _Job, name: str, problem: str) -> None:
        if job is not self._job:
            return
        if problem:
            self._next(job, problem, name)
            return
        self._job, self.state = None, QUIET
        job.done("")

    def _sounds(self, job: _Job, name: str, log_name: str, settings: Mapping[str, Any]) -> None:
        job.by, self.state, self._sounded = name, SOUNDING, self.clock()
        self.note = self.title(name) if self.voices else ""
        self.because = ", ".join(f"{title} {why}" for title, why in job.skipped)
        job.began(name, log_name, settings)
        self.changed()

    # ---- this computer's voice -------------------------------------------------------------------
    def _own(self, job: _Job) -> str:
        if self.own is None:
            return NO_VOICE
        if why := self.own.available():
            return why
        if hasattr(self.own, "rate"):
            self.own.rate = rate_of(self.pace)
        moment = moments(job.line.text, pace=self.pace)
        self.moment = _from(moment, job.since)
        self._stretches = stretches(job.line.text, pace=self.pace)
        self._by_word = False
        self._skipped, self._starts = moment(job.since) if job.since else 0.0, 0.0
        self._loud = ()
        self._sounds(job, COMPUTER, self.own.name, self.own.settings)
        self.own.speak(
            job.line.text[job.since :], lambda problem="": self._ended(job, COMPUTER, problem)
        )
        return ""

    # ---- a voice of the settings -----------------------------------------------------------------
    def _made(self, job: _Job, voice: VoiceConfig) -> str:
        if self._can_play() and (got := self._recorded(voice, job.line)) is not None:
            self._play(job, voice, got)
            return ""
        if why := voice.missing():
            return why
        if self.player is None or self.library is None:
            return "cannot be played here"
        if why := self.player.available():
            return f"cannot be played: {why}"
        doing, why = self._request(voice, job.line)
        if doing is None:
            return why
        self.state = MAKING
        self.note = f"asking {voice.title}"
        limit = time.monotonic() + voice.slow_after

        def look() -> None:
            if job is not self._job:
                return
            if doing.ended.is_set():
                self._making.pop((voice.name, job.line.text), None)  # chosen anew, it is asked anew
                if doing.got is None:
                    self._next(job, doing.why, voice.name)
                else:
                    self._play(job, voice, doing.got)
            elif time.monotonic() >= limit:
                self._next(job, f"took longer than {voice.slow_after:g} s", voice.name)
            else:
                self.after(TICK, look)

        self.after(TICK, look)
        return ""

    def _play(self, job: _Job, voice: VoiceConfig, got: Recording) -> None:
        low, high = PACES
        pace = min(max(self.pace, low), high)
        length = seconds_of(got.path)
        moment = moments(job.line.text, got.words, length, pace)
        self._stretches = stretches(job.line.text, got.words, length, pace)
        self._by_word = by_word(job.line.text, got.words)
        since = job.since if getattr(self.player, "can_skip", False) else 0
        skip = {"since": moment(since) * pace} if since else {}  # seconds of the recording
        self.moment = _from(moment, since)
        self._skipped, self._starts = moment(since) if since else 0.0, PLAYER_STARTS
        self._loud, self._paced = loudness(got.path), pace
        self._sounds(job, voice.name, voice.name, voice.settings)
        if note := self.player.note(pace):
            self.because = ", ".join(x for x in (self.because, note) if x)
        self.player.play(
            got.path, pace, lambda problem="": self._ended(job, voice.name, problem), **skip
        )

    def _recorded(self, voice: VoiceConfig, line: Line) -> Recording | None:
        if self.library is None:
            return None
        return self.library.find(line.text, voice)

    def _refusal(self, voice: VoiceConfig, line: Line) -> str:
        """Why ``voice`` may not or cannot be asked for ``line``."""
        if why := voice.missing():
            return why
        if voice.remote and not line.written:
            return "is only given text written to be spoken"
        if self.library is None or self.after is None or not self._can_play():
            return "cannot be played here"
        if self.library.over_limit(voice, len(line.text)):
            return "is over its limit for this month"
        return ""

    def _request(self, voice: VoiceConfig, line: Line) -> tuple[_Making | None, str]:
        """Ask ``voice`` for a recording (or join the request that is on its way): the one place
        where a text leaves this program."""
        key = (voice.name, line.text)
        now = time.monotonic()
        for old, m in list(self._making.items()):
            if m.ended.is_set() and (m.got is not None or now - m.at > FRESH):
                del self._making[old]
        if key in self._making:
            return self._making[key], ""
        if why := self._refusal(voice, line):
            return None, why
        busy = [k for k, m in self._making.items() if not m.ended.is_set() and k[0] == voice.name]
        if len(busy) >= AT_ONCE:
            return None, "is still busy"
        library = self.library
        if why := library.count(voice, line.text):
            return None, why
        doing = self._making[key] = _Making()

        def run() -> None:
            began = time.monotonic()
            try:
                made = making.make(voice, line.text, self._closing)
                took = time.monotonic() - began
                doing.got = library.add(line.text, voice, made.data, made.kind, took, made.words)
            except making.MakingError as exc:
                doing.why = f"failed: {exc}"
            except Exception as exc:  # noqa: BLE001 - the next voice speaks, and says why
                doing.why = f"failed: {exc or type(exc).__name__}"
            finally:
                doing.at = time.monotonic()
                doing.ended.set()

        threading.Thread(target=run, name=f"voice-{voice.name}", daemon=True).start()
        return doing, ""
