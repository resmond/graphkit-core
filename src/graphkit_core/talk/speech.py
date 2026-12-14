"""Voices: what reads a text aloud. ``SpdSay`` is this computer's own, on Linux.

It runs ``spd-say``, speech-dispatcher's command, once for each text (no shell). Two things about
speech-dispatcher shape it (checked with 0.12.1):

- Ending ``spd-say`` does not end the speech, which belongs to the server; and ``spd-say --cancel``
  silences every program. The server's own protocol (SSIP) can cancel one client's messages by the
  client's number, but has no way to ask for the number of another client. Numbers are given in
  order, so we ask for one before ``spd-say`` starts and one once it has connected (its process has
  a socket): when there is exactly one number between them, it is ours. If another program
  connected in that moment, the number is unsure, nothing is cancelled, and the text is read to
  its end: never silence another program.
- The default priority cuts off what another program is saying. ``notification`` gives way: the
  text is dropped when another program is speaking, or starts to. (``progress`` would wait for the
  other, but a text cancelled while it waits is then said all the same.)

The work is done on a thread of its own. Its end is looked for with the host's timer (``after``),
so ``done`` is called on the window's thread.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

RATES = (-100, 100)  # speech-dispatcher's: slowest, fastest; 0 is the voice's own speed
PACES = (0.5, 2.0)  # of every voice: 1 is its own speed, 2 twice as fast
TICK = 0.1  # s between looks at whether it has ended
QUICK = 0.02  # s between looks while spd-say is connecting (a few hundredths of a second)
FIND_SECONDS = 1.0  # s a stop waits for it to have connected, so that it can be cancelled
MAX_SECONDS = 300  # longer than any callout: the server hangs
SERVER_WAIT = 0.5  # s


def pace_of(rate: int) -> float:
    """A speech-dispatcher rate as the pace every voice shares."""
    low, high = RATES
    rate = min(max(rate, low), high)
    return 1 + rate / (100 if rate >= 0 else 200)


def rate_of(pace: float) -> int:
    low, high = PACES
    pace = min(max(pace, low), high)
    return round((pace - 1) * (100 if pace >= 1 else 200))


class Voice(Protocol):
    """``settings``: what changes how it sounds, so a recording can be told from another."""

    name: str

    @property
    def settings(self) -> Mapping[str, Any]: ...
    def available(self) -> str: ...  # "" when it can speak, else why not; quick
    def speak(self, text: str, done: Callable[[str], None]) -> None:
        """Start, and return at once. ``done(problem)`` when it has ended by itself ("": all
        was said); not after ``stop``."""

    def stop(self) -> None: ...  # at once, and only what this voice says


class SpdSay:
    name = "speech-dispatcher"

    def __init__(
        self,
        after: Callable[[float, Callable[[], None]], Any],
        rate: int = 0,
        command: str = "spd-say",
    ) -> None:
        self.after, self.rate, self.command = after, rate, command
        self._reading: _Reading | None = None

    @property
    def settings(self) -> dict[str, Any]:
        return {"rate": self.rate}

    def available(self) -> str:
        return "" if shutil.which(self.command) else f"{self.command} is not installed"

    def speak(self, text: str, done: Callable[[str], None]) -> None:
        self.stop()
        low, high = RATES
        rate = str(min(max(int(self.rate), low), high))
        words = [self.command, "--wait", "--application-name", "qt-graphkit"]
        words += ["--priority", "notification", "--rate", rate, "--", text]
        reading = self._reading = _Reading(words, self._reading)
        reading.start()

        def look() -> None:
            if reading.ended.is_set():
                if not reading.quiet.is_set():
                    done(reading.problem)
            elif not reading.quiet.is_set():
                self.after(TICK, look)

        self.after(TICK, look)

    def stop(self) -> None:
        if self._reading is not None:
            self._reading.quiet.set()


class _Reading(threading.Thread):
    """One run of ``spd-say``. Not a daemon: a program that ends waits until it is silent."""

    def __init__(self, words: list[str], before: _Reading | None) -> None:
        super().__init__(name="spoken-callout", daemon=False)
        self.words = words
        self.before = before if before is not None and before.is_alive() else None
        self.quiet, self.ended = threading.Event(), threading.Event()
        self.problem = ""

    def run(self) -> None:
        try:
            if self.before is not None:  # silent first: two at once would confuse the numbers
                self.before.join()
                self.before = None
            if not self.quiet.is_set():
                self._say()
        except OSError as exc:
            self.problem = exc.strerror or str(exc)
        finally:
            self.ended.set()

    def _say(self) -> None:
        number = _Number()
        null = subprocess.DEVNULL
        run = subprocess.Popen(self.words, stdin=null, stdout=null, stderr=subprocess.PIPE)
        limit = time.monotonic() + MAX_SECONDS
        while run.poll() is None:
            stop = self.quiet.wait(QUICK if number.open else TICK)
            number.look(run.pid)
            if stop or time.monotonic() > limit:
                self._silence(run, number)
                if not stop:
                    self.problem = "the speech server does not answer"
                return
        said = run.communicate()[1].decode("utf-8", "replace").strip()
        if run.returncode:
            last = said.splitlines()[-1] if said else f"it ended with {run.returncode}"
            self.problem = f"spd-say: {last[:120]}"

    @staticmethod
    def _silence(run: subprocess.Popen, number: _Number) -> None:
        limit = time.monotonic() + FIND_SECONDS
        while number.open and run.poll() is None and time.monotonic() < limit:
            time.sleep(QUICK)
            number.look(run.pid)
        run.kill()
        run.communicate()
        number.cancel()


class _Number:
    """Finds out which of the server's clients ``spd-say`` is (see the module's top)."""

    def __init__(self) -> None:
        self.ours: int | None = None
        self.open = True  # still to be found out
        self._seen = False
        self._last = _ask_number()  # 0: no server yet, so spd-say starts it and comes first

    def look(self, pid: int) -> None:
        if not self.open or not _has_socket(pid):
            return
        if not self._seen:  # a moment more: a socket is made just before it connects
            self._seen = True
            return
        now = _ask_number()
        between = now - self._last - 1
        if not now:
            return  # the server is starting
        if between == 1:
            self.ours = now - 1
        self.open = between == 0  # else known, or unsure for good
        self._last = now

    def cancel(self) -> None:
        if self.ours is not None:
            _ssip(f"CANCEL {self.ours}")
            time.sleep(0.15)  # its text may have been on the way to the server
            _ssip(f"CANCEL {self.ours}")


def _has_socket(pid: int) -> bool:
    """Whether a process has a socket open (Linux; elsewhere never, so its number stays unsure)."""
    try:
        with os.scandir(f"/proc/{pid}/fd") as files:
            return any(os.readlink(f.path).startswith("socket:") for f in files)
    except OSError:
        return False


def _ask_number() -> int:
    """The number the server gives a client that connects now; 0 when there is no answer."""
    reply = _ssip("HISTORY GET CLIENT_ID")
    number = reply.removeprefix("245-")
    return int(number) if number.isdigit() else 0


def _address() -> str:
    """speech-dispatcher's socket for this user, as its own clients find it."""
    given = os.environ.get("SPEECHD_ADDRESS", "")
    if given:
        kind, _, path = given.partition(":")
        return path if kind == "unix_socket" else ""
    base = os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache"
    return str(Path(base) / "speech-dispatcher" / "speechd.sock")


def _ssip(command: str) -> str:
    """The first line the server answers; empty when it cannot be reached."""
    path = _address()
    if not path or not hasattr(socket, "AF_UNIX"):
        return ""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(SERVER_WAIT)
            s.connect(path)
            with s.makefile("rwb") as f:
                f.write(command.encode("ascii") + b"\r\n")
                f.flush()
                first = f.readline().decode("utf-8", "replace").strip()
                f.write(b"QUIT\r\n")
                f.flush()
            return first
    except OSError:
        return ""
