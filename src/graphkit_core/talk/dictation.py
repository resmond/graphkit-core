"""Speaking a quick note (qt-graphkit D68, no Qt): the microphone while a note is spoken, and what
the speech server makes of it.

Unlike Listening (``hearing``, D51), a note is dictated as a whole: the microphone runs while
the person speaks, the sound so far is heard again now and then (the words appear as they are
heard), and once more as a whole when they stop. The recorder and the speech server are the
settings' ``[hearing]`` (``HearingConfig``); nothing here names a machine.

- ``speech_here``: whether a note can be spoken here, and why not;
- ``Dictation``: the microphone, while a note is spoken;
- ``speaking``: whether sound holds speech, by loudness alone (a recogniser invents words in
  silence); ``level``: how loud the last moment is, and whether it clips;
- ``transcribe``: the words in the sound (nothing when there is no speech in it);
- ``microphone``: the name of the system's default input.
"""

from __future__ import annotations

import math
import socket
import subprocess
import threading
from array import array
from dataclasses import dataclass

from graphkit_core.talk.hearing import RATE, WIDTH, HearingConfig, HearingError
from graphkit_core.talk.hearing import transcribe as wyoming

FRAME = RATE * WIDTH // 50  # 20 ms


@dataclass(frozen=True)
class Speech:
    can: bool
    why: str = ""  # when it can't


def speech_here(config: HearingConfig, timeout: float = 0.6) -> Speech:
    """Whether a note can be spoken here: a recorder command and the speech server answering."""
    if not config.server:
        return Speech(False, "no speech server is set ([hearing] server in the settings)")
    if not config.command():
        return Speech(False, "no recorder (pw-record or arecord)")
    try:
        address = config.address()
        with socket.create_connection(address, timeout=timeout):
            pass
    except (OSError, HearingError):
        return Speech(False, "the speech server does not answer")
    return Speech(True)


def speaking(sound: bytes, loud: int = 300, needed: float = 0.25) -> bool:
    """Whether the sound holds at least ``needed`` seconds louder than ``loud``."""
    frames = 0
    for i in range(0, len(sound) - FRAME + 1, FRAME):
        a = array("h", sound[i : i + FRAME])[::4]
        if a and (sum(x * x for x in a) / len(a)) ** 0.5 > loud:
            frames += 1
    return frames * 0.02 >= needed


def level(sound: bytes, seconds: float = 0.1) -> tuple[float, bool]:
    """How loud the last ``seconds`` are (0..1, on a decibel-like scale), and whether they
    clip."""
    n = int(RATE * seconds) * WIDTH
    tail = sound[-n:] if len(sound) >= n else sound
    a = array("h", tail[: len(tail) - len(tail) % WIDTH])
    if not a:
        return 0.0, False
    rms = (sum(x * x for x in a) / len(a)) ** 0.5
    clipped = sum(1 for x in a if abs(x) >= 32700) / len(a) > 0.01
    return max(0.0, min(1.0, (20 * math.log10(max(rms, 1)) - 30) / 60)), clipped


def transcribe(config: HearingConfig, sound: bytes) -> str:
    """The words in the sound, from the speech server ("" when there is no speech in it)."""
    if not speaking(sound):
        return ""
    return wyoming(config.address(), sound)


class Dictation:
    """The microphone, while a note is spoken: ``start``, ``sound`` (so far), ``stop``."""

    def __init__(self, config: HearingConfig) -> None:
        self.config = config
        self.proc: subprocess.Popen | None = None
        self.buf = bytearray()
        self.lock = threading.Lock()

    @property
    def on(self) -> bool:
        return self.proc is not None

    def start(self) -> None:
        command = self.config.command()
        if not command:
            raise HearingError("no recorder (pw-record or arecord)")
        self.buf = bytearray()
        self.proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc: subprocess.Popen) -> None:
        while proc.poll() is None and proc.stdout is not None:
            chunk = proc.stdout.read(3200)
            if not chunk:
                break
            with self.lock:
                self.buf.extend(chunk)

    def sound(self) -> bytes:
        with self.lock:
            return bytes(self.buf)

    def stop(self) -> bytes:
        proc, self.proc = self.proc, None
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        return self.sound()


def microphone() -> str:
    """The name of the microphone that will be heard (the system's default input), if known."""
    try:
        out = subprocess.run(
            ["wpctl", "inspect", "@DEFAULT_AUDIO_SOURCE@"],
            capture_output=True,
            text=True,
            timeout=2,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    for line in out.splitlines():
        if "node.description" in line:
            return line.split("=", 1)[1].strip().strip('"')
    return ""
