"""Playing a recording, with a program that is on this computer (no shell, on a thread of its own).

The pace is applied here, and changes how long it takes, not the pitch (``atempo``). The first of
these that is there plays:

1. ``ffplay``, which does both;
2. ``ffmpeg`` for the pace, then ``pw-play``, ``paplay`` or ``aplay``;
3. one of those three alone, without the pace; ``note`` says so.

Stopping ends our own program, so nothing else that sounds is touched.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

TICK = 0.05  # s between looks at whether it has ended
PLAIN = ("pw-play", "paplay", "aplay")
MAX_SECONDS = 600
NO_PLAYER = "there is no program to play sound (ffplay, pw-play, paplay or aplay)"


class Player(Protocol):
    def available(self) -> str: ...  # "" when it can play, else why not
    def note(self, pace: float) -> str: ...  # what it cannot do for this pace
    def play(self, path: Path, pace: float, done: Callable[[str], None]) -> None:
        """Start, and return at once. ``done(problem)`` when it has ended; not after ``stop``. One
        that ``can_skip`` also takes ``since``, the second of the recording to begin at."""

    def stop(self) -> None: ...  # at once, and only what this player plays


class FoundPlayer:
    def __init__(self, after: Callable[[float, Callable[[], None]], Any]) -> None:
        self.after = after
        self._playing: _Playing | None = None

    @staticmethod
    def _plain() -> str:
        return next((p for p in PLAIN if shutil.which(p)), "")

    def available(self) -> str:
        return "" if shutil.which("ffplay") or self._plain() else NO_PLAYER

    def note(self, pace: float) -> str:
        if abs(pace - 1) < 0.01 or shutil.which("ffplay") or shutil.which("ffmpeg"):
            return ""
        return "at its own pace: ffplay is not installed"

    @property
    def can_skip(self) -> bool:
        return bool(shutil.which("ffplay"))

    def steps(self, path: Path, pace: float, spare: Path, since: float = 0.0) -> list[list[str]]:
        """The programs to run, one after the other. ``spare``: a file one may make."""
        source = f"file:{path.absolute()}"
        tempo = [] if abs(pace - 1) < 0.01 else ["-af", f"atempo={pace:.3f}"]
        if shutil.which("ffplay"):
            quiet = ["-nodisp", "-autoexit", "-hide_banner", "-loglevel", "error"]
            skip = ["-ss", f"{since:.3f}"] if since > 0 else []
            return [["ffplay", *quiet, *tempo, *skip, "-i", source]]
        plain = self._plain()
        if shutil.which("ffmpeg") and (tempo or path.suffix != ".wav"):
            quiet = ["-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
            made = f"file:{spare}"
            return [
                ["ffmpeg", *quiet, "-i", source, *tempo, "-f", "wav", made],
                [plain, str(spare)],
            ]
        return [[plain, str(path.absolute())]]

    def play(
        self, path: Path, pace: float, done: Callable[[str], None], since: float = 0.0
    ) -> None:
        self.stop()
        playing = self._playing = _Playing(lambda spare: self.steps(path, pace, spare, since))
        playing.start()

        def look() -> None:
            if playing.quiet.is_set():
                return
            if playing.ended.is_set():
                done(playing.problem)
            else:
                self.after(TICK, look)

        self.after(TICK, look)

    def stop(self) -> None:
        if self._playing is not None:
            self._playing.silence()
            self._playing = None


class _Playing(threading.Thread):
    """Not a daemon: an app that ends is silent first."""

    def __init__(self, steps: Callable[[Path], list[list[str]]]) -> None:
        super().__init__(name="recording", daemon=False)
        self.steps = steps
        self.quiet, self.ended = threading.Event(), threading.Event()
        self.problem = ""
        self._lock = threading.Lock()
        self._run: subprocess.Popen | None = None

    def silence(self) -> None:
        with self._lock:  # either it has not started yet, and will not, or it is ended now
            self.quiet.set()
            if self._run is not None and self._run.poll() is None:
                self._run.kill()

    def run(self) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="playing-") as folder:
                for words in self.steps(Path(folder) / "paced.wav"):
                    if not self._step(words):
                        return
        except OSError as exc:
            self.problem = f"could not be played: {exc.strerror or exc}"
        finally:
            self.ended.set()

    def _step(self, words: list[str]) -> bool:
        null = subprocess.DEVNULL
        with self._lock:
            if self.quiet.is_set():
                return False
            self._run = subprocess.Popen(
                words,
                stdin=null,
                stdout=null,
                stderr=subprocess.PIPE,
                env=os.environ | {"SDL_VIDEODRIVER": "dummy"},  # ffplay needs no screen for sound
            )
        try:
            said = self._run.communicate(timeout=MAX_SECONDS)[1]
        except subprocess.TimeoutExpired:
            self._run.kill()
            self._run.communicate()
            said = b"it did not end"
        if self._run.returncode and not self.quiet.is_set():
            lines = said.decode("utf-8", "replace").strip().splitlines()
            why = lines[-1][:120] if lines else f"it ended with {self._run.returncode}"
            self.problem = f"could not be played: {Path(words[0]).name}: {why}"
            return False
        return not self.quiet.is_set()
