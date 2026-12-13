"""What a presenter's window says beside the strip (no Qt; qt-graphkit D49, proposed): the time
since the start, what the person last pressed, and the words of the voice. It asks no clock: each
call is told what time it is. Nothing of it is kept or logged.
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.talk.controls import COMING, MAKING_IT, SAID, SAYING, SILENT, Aloud

VOICE = {
    COMING: "About to be said",
    MAKING_IT: "The voice is getting ready",
    SAYING: "Being said now",
    SAID: "Was said",
    SILENT: "On the screen only: Speaking is off",
}
NOTHING_SAID = "The voice has nothing to say now"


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
