"""What a presenter's window says beside the strip (no Qt; unit 2 of the live reviews, qt-graphkit
D49, D96, D100): the time since the start, what the person last pressed, and the words of the voice.
It asks no clock: each call is told what time it is. Nothing of it is kept or logged.

**Where the eye belongs** (qt-graphkit D96): one thing in the window is amber, and ``attention``
says which. The words while they are read aloud; then what the person is to do: click in the main
window, answer the question, or go on.

**The button that goes on** (D100) is amber with half the strength (``GO_ON_LEVEL``). It rises
quickly when the person is done (``RISES``: Enter), and slowly when they only stopped typing: that
takes ``TYPING`` seconds without a key. While something typed is not saved, the button saves it.
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.sequence.model import Strip
from graphkit_core.sequence.track import Notes
from graphkit_core.talk.controls import COMING, MAKING_IT, SAID, SAYING, SILENT, Aloud

VOICE = {
    COMING: "About to be said",
    MAKING_IT: "The voice is getting ready",
    SAYING: "Being said now",
    SAID: "Was said",
    SILENT: "On the screen only: Speaking is off",
}
NOTHING_SAID = "The voice has nothing to say now"

# what has the attention: the words, the answer to the question, what is to be done in the main
# window, the button that goes on, or nothing (it is over)
WORDS, ANSWER, DO, GO_ON, NOWHERE = "words", "answer", "do", "go on", ""
GOES_ON = "Continue… (space bar)"
SAVE = "Save comment? (press Enter or click here)"
CLEAR = "Clear comment"
GO_ON_LEVEL = 0.5  # how strongly it is amber
TYPING = 20.0  # s without a key: until then they are thinking, not done
RISES, RISES_SLOWLY = 0.5, 4.0  # s until it has that strength


def is_question(text: str) -> bool:
    """Whether a script's question asks something: "Press Next to go on." does not."""
    return "?" in text


def attention(
    notes: Notes,
    aloud: Aloud | None,
    can_go_on: bool,
    question: str = "",
    typing: bool = False,
    typed: bool = False,
    answered: bool = False,
) -> str:
    """The one thing that has the attention now. ``question``: what can be answered here ("":
    nothing); ``typing``: the person is at it this moment; ``typed``: they did at this step, so the
    voice does not call them back; ``answered``: an answer is there."""
    if typing:
        return ANSWER
    reading = aloud.state in (COMING, MAKING_IT, SAYING) if aloud else notes.coming
    if reading and not typed:
        return WORDS
    if notes.do:
        return DO
    if is_question(question) and not answered:
        return ANSWER
    return GO_ON if can_go_on else NOWHERE


def read_along(notes: Notes, aloud: Aloud | None, voiced: bool) -> str:
    """The words to show large, exactly as they are said, so that the eye can follow the voice
    (qt-graphkit D98). ``voiced``: the last callout was read aloud. Empty: show the notes' own
    words, as nobody reads, or it is not known what is said."""
    if not notes.spoken or not voiced or (aloud is not None and aloud.state == SILENT):
        return ""
    return aloud.text if aloud is not None else notes.spoken


def go_on_says(strip: Strip, notes: Notes, unsaved: bool = False) -> tuple[str, bool]:
    """The words of the large button that goes on, and whether it can be pressed now ("": there is
    nothing to go on to). While something typed is ``unsaved`` it saves that, and does not go on.
    While something is to be done in the main window it says what."""
    if unsaved:
        return SAVE, True
    if notes.do:
        return notes.do, False
    if not strip.can_next:
        return "", False
    return (GOES_ON if strip.next_says == "Next" else f"{strip.next_says} (space bar)"), True


def ago(seconds: float) -> str:
    """Coarse on purpose: a number that changes every second draws the eye."""
    if seconds < 10:
        return "just now"
    if seconds < 60:
        return f"{int(seconds // 10) * 10} s ago"
    return f"{int(seconds // 60)} min ago"


def voice_head(aloud: Aloud | None) -> str:
    return VOICE[aloud.state] if aloud is not None else NOTHING_SAID


class Presenting:
    """The time and the last press, for one window."""

    def __init__(self) -> None:
        self._began: float | None = None
        self._pressed: tuple[str, float] | None = None

    def step(self, number: int, now: float) -> None:
        """The sequence is at this step: the time runs from the first one on."""
        if number and self._began is None:
            self._began = now

    def restart(self, now: float | None = None) -> None:
        """From 0 again: at the next step, or from ``now``."""
        self._began = now

    def time(self, now: float) -> str:
        """Minutes and seconds since the start ("": it has not begun)."""
        if self._began is None:
            return ""
        whole = max(int(now - self._began), 0)
        hours, minutes = whole // 3600, whole // 60 % 60
        return f"{hours}:{minutes:02d}:{whole % 60:02d}" if hours else f"{minutes}:{whole % 60:02d}"

    def press(self, what: str, now: float) -> None:
        if what := " ".join(what.split()):
            self._pressed = (what[:80], now)

    def pressed(self, now: float) -> str:
        if self._pressed is None:
            return ""
        what, at = self._pressed
        return f"{what}, {ago(now - at)}"


def screen_for(main: str, screens: Sequence[str], kept: str = "") -> str:
    """The screen a presenter's window opens on: where it was last, unless the main window is there
    now; else another one than the main window's; with one screen, that one."""
    others = [s for s in screens if s != main]
    if kept in others:
        return kept
    return others[0] if others else main
