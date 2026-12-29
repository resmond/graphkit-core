"""Listening through a recorder command and a speech server (qt-graphkit D51, no Qt).

``Hearing`` is the recogniser of ``controls.Talk``. While Listening is on:

- a **recorder** command writes the microphone's sound to its output (``RECORDERS``: 16 kHz, mono,
  16 bit, without a header). It runs only then;
- ``Stretches`` cuts the sound at pauses, by loudness alone. Silence is never sent: a recogniser
  invents words in it;
- every ``EVERY`` seconds of speech the stretch so far is sent to the server again, one request at
  a time, and once more as a whole when it ended. What is settled of it: ``capture.Line``.

The server speaks the Wyoming protocol (``transcribe``: JSON lines over TCP). The sound is kept in
memory only, and not heard at all while the app speaks. Threads read the recorder and wait for the
server; everything else is done in ``after``'s thread.
"""

from __future__ import annotations

import contextlib
import json
import queue
import shlex
import shutil
import socket
import subprocess
import threading
import time
from array import array
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from graphkit_core.talk.controls import HEARING, IDLE, WORKING, Ears

RATE, WIDTH = 16000, 2
SECOND = RATE * WIDTH  # bytes
FRAME = SECOND // 50
EVERY = 0.6  # seconds of new sound between two looks at a stretch
PAUSE, BRIEF = 0.7, 0.25  # seconds of quiet that end a stretch; a long one
LONG, LONGEST = 12, 20  # seconds
LEAD, TRAIL = 0.3, 0.2  # seconds kept around a stretch
ECHO = 0.4  # seconds the app's own voice is still in the room
TICK = 0.05
QUIETEST, LOUDEST = 120, 1500  # the loudness that counts as speech lies between
NO_SOUND = 4.0  # seconds without a byte from the recorder
CONNECT, ANSWER = 3.0, 15.0  # seconds
PORT = 10300
RECORDERS = (
    "pw-record --raw --rate 16000 --channels 1 --format s16 --latency 50ms -",
    "arecord -q -t raw -f S16_LE -r 16000 -c 1",
)


class HearingError(Exception):
    pass


@dataclass(frozen=True)
class HearingConfig:
    """``[hearing]`` in the settings: ``server`` ("host" or "host:port"), and the ``recorder``
    command if the usual ones do not do."""

    server: str = ""
    recorder: str = ""

    def address(self) -> tuple[str, int]:
        host, _, port = self.server.rpartition(":") if ":" in self.server else (self.server, "", "")
        if port and not port.isdigit():
            raise HearingError(f"{self.server}: not host:port")
        return host, int(port or PORT)

    def command(self) -> list[str]:
        """What records, or nothing if it is not installed."""
        found = (shlex.split(c) for c in ((self.recorder,) if self.recorder else RECORDERS))
        return next((c for c in found if c and shutil.which(c[0])), [])


def transcribe(address: tuple[str, int], sound: bytes, rate: int = RATE) -> str:
    """The words in ``sound`` (mono, 16 bit)."""
    form = {"rate": rate, "width": WIDTH, "channels": 1}
    with socket.create_connection(address, timeout=CONNECT) as link, link.makefile("rwb") as f:
        link.settimeout(ANSWER)

        def send(kind: str, data: dict, payload: bytes = b"") -> None:
            head = {"type": kind, "data": data}
            if payload:
                head["payload_length"] = len(payload)
            f.write(json.dumps(head).encode() + b"\n" + payload)

        send("transcribe", {"language": "en"})
        send("audio-start", form)
        for i in range(0, len(sound), SECOND):
            send("audio-chunk", form, sound[i : i + SECOND])
        send("audio-stop", {})
        f.flush()
        while line := f.readline():
            head = json.loads(line)
            data = dict(head.get("data") or {})
            if head.get("data_length"):
                data |= json.loads(f.read(head["data_length"]))
            if head.get("payload_length"):
                f.read(head["payload_length"])
            if head.get("type") == "transcript":
                return " ".join(str(data.get("text") or "").split())
            if head.get("type") == "error":
                raise HearingError(str(data.get("text") or "the server failed"))
    raise HearingError("the server hung up")


def loudness(frame: bytes) -> float:
    some = array("h", frame)[::4]
    return (sum(x * x for x in some) / max(len(some), 1)) ** 0.5


class Stretches:
    """Sound cut at pauses. ``sound``: the stretch going on (empty between them)."""

    def __init__(self) -> None:
        # how loud it is when nobody speaks: at first what is heard first; falls at once, rises
        # slowly
        self.floor = 0.0
        self.sound = bytearray()
        self._lead: deque[bytes] = deque(maxlen=round(LEAD * 50))
        self._part = b""  # of a frame
        self._loud = self._quiet = 0  # frames in a row
        self._voiced = 0

    def feed(self, data: bytes) -> list[bytes]:
        """The stretches that ended in ``data``."""
        data, ended = self._part + data, []
        whole = len(data) - len(data) % FRAME
        self._part = data[whole:]
        for i in range(0, whole, FRAME):
            if (done := self._frame(data[i : i + FRAME])) is not None:
                ended.append(done)
        return ended

    def _frame(self, frame: bytes) -> bytes | None:
        level = loudness(frame)
        self.floor = min(level, self.floor * 1.003 + 0.05 if self.floor else LOUDEST / 3)
        loud = level > min(max(3 * self.floor, QUIETEST), LOUDEST)
        self._loud, self._quiet = (self._loud + 1, 0) if loud else (0, self._quiet + 1)
        if not self.sound:
            self._lead.append(frame)
            if self._loud >= 3:
                self.sound += b"".join(self._lead)
                self._lead.clear()
                self._voiced = self._loud
            return None
        self.sound += frame
        self._voiced += loud
        long = len(self.sound) / SECOND
        if self._quiet >= 50 * (PAUSE if long < LONG else BRIEF) or long >= LONGEST:
            return self.end()
        return None

    def end(self) -> bytes | None:
        """End the stretch now. None: there is none, or it was a click and no speech."""
        sound, self.sound = self.sound, bytearray()
        extra = self._quiet * FRAME - round(TRAIL * 50) * FRAME
        self._loud = self._quiet = 0
        if not sound:
            return None
        return bytes(sound[: len(sound) - max(extra, 0)]) if self._voiced >= 6 else b""

    def forget(self) -> None:
        """What was heard so far is not wanted."""
        self.sound = bytearray()
        self._lead.clear()
        self._part, self._loud, self._quiet = b"", 0, 0


class Hearing:
    """``controls.Recogniser``. ``after(seconds, call)`` calls back in the caller's thread."""

    name = "speech server"

    def __init__(
        self,
        after: Callable[[float, Callable[[], None]], Callable[[], None]],
        config: HearingConfig,
    ) -> None:
        self._after, self.config = after, config
        self._run: _Run | None = None

    def available(self) -> str:
        if not self.config.server:
            return "no speech server in the settings"
        if not self.config.command():
            return "no recorder (pw-record or arecord) found"
        return ""

    def start(self, ears: Ears) -> None:
        if self._run is not None:
            self._run.close()
        self._run = _Run(self._after, self.config.address(), self.config.command(), ears)

    def stop(self) -> bool:
        return self._run is not None and self._run.finish()

    def cut(self, then: Callable[[], None]) -> None:
        if self._run is None or self._run.closed:
            then()
        else:
            self._run.cut(then)

    def drop(self) -> None:
        if self._run is not None:
            self._run.drop()


class _Run:
    """From one ``start`` to its end."""

    def __init__(self, after, address: tuple[str, int], command: list[str], ears: Ears) -> None:
        self._after, self._address, self._ears = after, address, ears
        self.closed = self._deaf = False  # _deaf: the recorder has ended, words may still come
        self._stretches = Stretches()
        self._due: deque[bytes | Callable[[], None]] = deque()  # ended stretches, and who waits
        self._seen = 0  # bytes of the stretch going on that were sent
        self._number = 0  # of the last drop: an answer from before it is not wanted
        self._busy = False
        self._muted_until = 0.0
        self._began = time.monotonic()
        self._sounds: queue.SimpleQueue[bytes | str] = queue.SimpleQueue()  # str: it ended
        self._jobs: queue.SimpleQueue[tuple[int, bool, bytes] | None] = queue.SimpleQueue()
        self._answers: queue.SimpleQueue[tuple[int, bool, str, str]] = queue.SimpleQueue()
        self._recorder = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        threading.Thread(target=self._record, name="recorder", daemon=True).start()
        threading.Thread(target=self._ask, name="speech-server", daemon=True).start()
        self._after(TICK, self._tick)

    # ---- the threads -------------------------------------------------------------------------
    def _record(self) -> None:
        run = self._recorder
        with run.stdout, run.stderr:
            while data := run.stdout.read1(SECOND):
                self._sounds.put(data)
            said = run.stderr.read().decode(errors="replace").strip().splitlines()
        run.wait()
        self._sounds.put(said[-1] if said else "the recorder ended")

    def _ask(self) -> None:
        try:  # a server that is not there is said at once, not after the first sentence
            socket.create_connection(self._address, timeout=CONNECT).close()
        except OSError as exc:
            self._answers.put((0, False, "", self._why(exc)))
            return
        while (job := self._jobs.get()) is not None:
            number, whole, sound = job
            text = problem = ""
            try:
                text = transcribe(self._address, sound)
            except (OSError, ValueError, HearingError) as exc:
                problem = self._why(exc)
            self._answers.put((number, whole, text, problem))

    @staticmethod
    def _why(exc: Exception) -> str:
        if isinstance(exc, TimeoutError):
            return "the speech server does not answer"
        if isinstance(exc, OSError):
            return f"the speech server cannot be reached ({exc.strerror or exc})"
        return f"the speech server: {exc}"

    # ---- the caller's thread -----------------------------------------------------------------
    def _tick(self) -> None:
        if self.closed:
            return
        self._hear()
        self._take_answers()
        self._next()
        if not self.closed:
            self._after(TICK, self._tick)

    def _hear(self) -> None:
        now = time.monotonic()
        if self._ears.app_speaks():
            self._muted_until = now + ECHO
            self._stretches.forget()
        while not self._sounds.empty():
            data = self._sounds.get()
            if self._deaf:
                continue
            if isinstance(data, str):
                self._fail(f"the microphone cannot be heard ({data})")
                return
            self._began = 0.0
            if now < self._muted_until:
                continue
            for sound in self._stretches.feed(data):
                self._ended(sound)
        if self._stretches.sound:
            self._ears.hearing()
        if self._began and not self._deaf and now - self._began > NO_SOUND:
            self._fail("no sound comes from the microphone")

    def _ended(self, sound: bytes | None) -> None:
        self._seen = 0
        if sound is not None:
            self._due.append(sound)

    def _take_answers(self) -> None:
        while not self.closed and not self._answers.empty():
            number, whole, text, problem = self._answers.get()
            self._busy = False
            if problem:
                self._fail(problem)
            elif number != self._number:
                continue
            elif whole:
                self._due.popleft()
                self._heard(text)
            elif text:
                self._ears.so_far(text)

    def _heard(self, text: str) -> None:
        left = any(isinstance(d, bytes) for d in self._due)
        self._ears.heard(text, HEARING if self._stretches.sound else WORKING if left else IDLE)

    def _next(self) -> None:
        while not self.closed and not self._busy and self._due:
            first = self._due[0]
            if callable(first):
                self._due.popleft()
                first()
            elif first:
                if not self._stretches.sound:
                    self._ears.working()
                self._send(True, first)
            else:  # no speech in it
                self._due.popleft()
                self._heard("")
        new = len(self._stretches.sound) - self._seen
        if not self.closed and not self._busy and not self._due and new >= EVERY * SECOND:
            self._seen = len(self._stretches.sound)
            self._send(False, bytes(self._stretches.sound))

    def _send(self, whole: bool, sound: bytes) -> None:
        self._busy = True
        self._jobs.put((self._number, whole, sound))

    def cut(self, then: Callable[[], None]) -> None:
        """End the stretch; ``then()`` once everything said until now was reported."""
        self._ended(self._stretches.end())
        self._due.append(then)

    def drop(self) -> None:
        """What was said until now is not wanted; who waits for it is told."""
        self._number += 1
        self._stretches.forget()
        self._seen = 0
        self._due = deque(d for d in self._due if callable(d))

    def finish(self) -> bool:
        """Close the microphone now; whether words are still to come."""
        self._stop_recorder()
        if self.closed:
            return False
        self._ended(self._stretches.end())
        if not self._due:
            self.close()
            return False
        self._due.append(self._over)
        return True

    def _over(self) -> None:
        self.close()
        self._ears.over()

    def _fail(self, why: str) -> None:
        self.close()
        self._ears.unavailable(why)

    def _stop_recorder(self) -> None:
        self._deaf = True
        with contextlib.suppress(OSError):
            self._recorder.terminate()

    def close(self) -> None:
        self.closed = True
        self._stop_recorder()
        self._jobs.put(None)
