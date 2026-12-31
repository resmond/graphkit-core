"""Whether a voice really says every line of a script (unit 9 of the live reviews, the rehearsal;
qt-graphkit D94).

When a voice fails, the next one speaks, and this computer's own at the last. That is right while
a person listens and wrong in a rehearsal, where nobody would notice. Here the lines are made ahead
as for a person (``Ahead``), but only the voice that is asked first counts. Then each recording is
looked at (is there sound in it?) and, with a speech server, heard back and compared with the line.

What this cannot tell: whether it is pleasant, and what the loudspeaker does with it.
"""

from __future__ import annotations

import re
import time
import wave
from array import array
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from graphkit_core.talk.ahead import Ahead
from graphkit_core.talk.hearing import HearingConfig, transcribe
from graphkit_core.talk.speaker import Line, Speaker
from graphkit_core.talk.timing import by_word

LIMIT = 180.0  # seconds for making all of them
RIGHT = 0.9  # of the words: a recogniser mishears one now and then
FAINT = 500  # the loudest sample of 32767: under it there is no speech
_NUMBERS = "zero one two three four five six seven eight nine ten".split()

Hear = Callable[[bytes, int], str]  # the sound (mono, 16 bit) and its rate: the words in it


@dataclass(frozen=True)
class Proof:
    """Of one line. ``why``: what is wrong with it ("": nothing)."""

    text: str
    seconds: float = 0.0  # how long it sounds
    heard: str = ""
    right: float = 0.0  # the part of its words that was heard
    why: str = ""
    timed: bool = False  # the eye can follow it word by word (qt-graphkit D98)


class NoSound:
    """A player for where nothing is played."""

    def available(self) -> str:
        return ""

    def note(self, _pace: float) -> str:
        return ""

    def play(self, _path: Path, _pace: float, done: Callable[[str], None]) -> None:
        done("")

    def stop(self) -> None: ...


def words(text: str) -> list[str]:
    """To compare by: small letters, without marks, numbers as digits."""
    found = re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower().replace("’", "'"))
    return [str(_NUMBERS.index(w)) if w in _NUMBERS else w for w in found]


def compare(said: str, heard: str) -> tuple[float, str]:
    """The part of the words of ``said`` that is in ``heard``, and what differs, in words. Words
    that are only written together or apart are the same."""
    a, b = words(said), words(heard)
    if "".join(a) == "".join(b):
        return 1.0, ""
    match = SequenceMatcher(None, a, b, autojunk=False)
    wrong, apart = 0, []
    for what, i, j, k, m in match.get_opcodes():
        if what == "equal" or "".join(a[i:j]) == "".join(b[k:m]):
            continue
        wrong += max(j - i, m - k)
        apart.append(f"“{' '.join(a[i:j])}” was heard as “{' '.join(b[k:m])}”")
    return max(0.0, 1 - wrong / max(len(a), 1)), "; ".join(apart)


def read_sound(path: Path) -> tuple[bytes, int]:
    """A recording as mono, 16 bit, and its rate."""
    with wave.open(str(path), "rb") as f:
        channels, width, rate = f.getnchannels(), f.getsampwidth(), f.getframerate()
        if width != 2:
            raise ValueError(f"{8 * width} bit sound cannot be looked at")
        data = f.readframes(f.getnframes())
    samples = array("h", data[: len(data) - len(data) % (2 * channels)])
    return samples[::channels].tobytes(), rate


def server(address: str) -> Hear:
    """What hears: the speech server at ``address`` (as in ``[hearing]``)."""
    where = HearingConfig(address).address()
    return lambda sound, rate: transcribe(where, sound, rate)


def prove(speaker: Speaker, lines: Iterable[Line], hear: Hear | None = None) -> list[Proof]:
    """Each line, made by the voice ``speaker`` asks first, and heard back by ``hear``. It waits
    until that is done. ``speaker``: one of its own, with ``NoSound``; ``after`` is set here."""
    due: list[tuple[float, Callable[[], None]]] = []
    speaker.after = lambda seconds, call: due.append((seconds, call))
    ahead = Ahead(speaker, lines, speaker.after)
    end = time.monotonic() + LIMIT
    ahead.start()
    while due and time.monotonic() < end:
        seconds, call = due.pop(0)
        time.sleep(seconds)
        call()
    ahead.stop()
    return [_prove(speaker, line, hear) for line in ahead.lines]


def _prove(speaker: Speaker, line: Line, hear: Hear | None) -> Proof:
    if why := speaker.why_not(line):
        return Proof(line.text, why=why)
    try:
        made = speaker.recording(line)
        sound, rate = read_sound(made.path)
    except (OSError, EOFError, ValueError, wave.Error) as exc:
        return Proof(line.text, why=f"its recording cannot be read: {exc}")
    samples = array("h", sound)
    seconds = len(samples) / rate
    if not samples or max(max(samples), -min(samples)) < FAINT:
        return Proof(line.text, seconds, why="its recording is silent")
    timed = by_word(line.text, made.words)
    if hear is None:
        return Proof(line.text, seconds, timed=timed)
    try:
        heard = hear(sound, rate)
    except Exception as exc:  # noqa: BLE001 - said in the report: it is not known to be right
        return Proof(line.text, seconds, why=f"it was not heard back: {exc or type(exc).__name__}")
    right, apart = compare(line.text, heard)
    return Proof(line.text, seconds, heard, right, "" if right >= RIGHT else apart, timed)


def report(proofs: list[Proof], title: str, heard: bool) -> list[str]:
    """For a person: a line for each that is wrong, then the sum."""
    out = [f"voice        “{p.text}”: {p.why}" for p in proofs if p.why]
    good = [p for p in proofs if not p.why]
    said = f"{title} said {len(good)} of {len(proofs)} lines"
    said += f", {sum(p.seconds for p in good):.0f} s"
    said += f", {sum(p.timed for p in good)} to follow word by word"
    if heard:
        exact = sum(p.right == 1 for p in good)
        said += f"; heard back, {exact} word for word"
        out += [
            f"voice        “{p.text}” was heard as “{p.heard}”: near enough"
            for p in good
            if p.right < 1
        ]
    return [*out, f"voice        {said}"]
