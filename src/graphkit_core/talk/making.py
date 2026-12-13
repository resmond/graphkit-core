"""Asking a voice of the settings for a recording (``voices``): the two kinds, each one call that
takes as long as it takes, so it is made on a thread of its own (``speaker``)."""

from __future__ import annotations

import base64
import contextlib
import json
import os
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass

from graphkit_core.talk.timing import Word, read_words
from graphkit_core.talk.voices import COMMAND, VoiceConfig

MAX_BYTES = 50_000_000  # no spoken line is this long
CHUNK = 65536
SHOWN = 120  # characters of a reason
PLAIN, TIMED = "/v1/audio/speech", "/dev/captioned_speech"  # TIMED: also when each word is said
NOT_THERE = (404, 405, 501)
_untimed: set[str] = set()  # servers that do not know TIMED


class MakingError(RuntimeError):
    """Why there is no recording, in a few words."""


@dataclass(frozen=True)
class Made:
    data: bytes
    kind: str  # wav or mp3
    words: tuple[Word, ...] = ()  # when each word is said, if the voice tells


def audio_kind(data: bytes) -> str:
    """``wav`` or ``mp3`` by its first bytes; empty when it is neither."""
    if data[:4] in (b"RIFF", b"RF64") and data[8:12] == b"WAVE":
        return "wav"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "mp3"
    return ""


def make(voice: VoiceConfig, text: str, ended: threading.Event) -> Made:
    """The recording. ``ended``: the app closes, so a command is ended too."""
    words: tuple[Word, ...] = ()
    if voice.kind == COMMAND:
        data = _command(voice, text, ended)
    else:
        data, words = _timed(voice, text) or (_http(voice, text), ())
    kind = audio_kind(data)
    if not kind:
        raise MakingError("gave no WAV or MP3 file" if data else "gave nothing")
    return Made(data, kind, words)


def _command(voice: VoiceConfig, text: str, ended: threading.Event) -> bytes:
    pipe = subprocess.PIPE
    group = {"start_new_session": True} if os.name == "posix" else {}
    try:
        run = subprocess.Popen(voice.arguments(), stdin=pipe, stdout=pipe, stderr=pipe, **group)
    except OSError as exc:
        raise MakingError(f"did not start: {exc.strerror or exc}") from None
    limit = time.monotonic() + voice.timeout
    given: bytes | None = text.encode("utf-8")
    while True:
        try:
            out, said = run.communicate(given, timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            given = None  # it has it: asked again, only wait on
            if ended.is_set() or time.monotonic() > limit:
                _end(run)
                raise MakingError(f"gave nothing within {voice.timeout:g} s") from None
    if run.returncode:
        lines = said.decode("utf-8", "replace").strip().splitlines()
        raise MakingError(_short(lines[-1]) if lines else f"ended with {run.returncode}")
    return out


def _end(run: subprocess.Popen) -> None:
    """The command and what it started."""
    with contextlib.suppress(OSError):
        if os.name == "posix":
            os.killpg(run.pid, signal.SIGKILL)
        else:
            run.kill()
    run.communicate()


class _Refused(MakingError):
    """The server answered that it does not."""

    def __init__(self, code: int, why: str) -> None:
        super().__init__(why)
        self.code = code


def _timed(voice: VoiceConfig, text: str) -> tuple[bytes, tuple[Word, ...]] | None:
    """The recording with its word times, from a server that gives them (None: it does not). A voice
    that costs money is asked once only, in the usual way."""
    if voice.paid or voice.url in _untimed:
        return None
    try:
        answer = json.loads(_http(voice, text, TIMED, {"stream": False}))
        data = base64.b64decode(answer["audio"])
    except _Refused as exc:
        if exc.code in NOT_THERE:
            _untimed.add(voice.url)
        return None
    except (ValueError, KeyError, TypeError):  # something else answers there
        _untimed.add(voice.url)
        return None
    return (data, read_words(answer.get("timestamps"))) if audio_kind(data) else None


def _http(
    voice: VoiceConfig, text: str, path: str = PLAIN, more: Mapping[str, object] | None = None
) -> bytes:
    body = voice.extra | {"input": text, "response_format": "wav"} | dict(more or {})
    if voice.voice:
        body["voice"] = voice.voice
    request = urllib.request.Request(
        f"{voice.url}{path}",
        json.dumps(body).encode("utf-8"),
        {
            "Content-Type": "application/json",
            "Accept": "audio/wav" if path == PLAIN else "application/json",
        },
        method="POST",
    )
    limit = time.monotonic() + voice.timeout
    parts, size = [], 0
    try:
        with urllib.request.urlopen(request, timeout=voice.timeout) as reply:
            while part := reply.read1(CHUNK):
                parts.append(part)
                size += len(part)
                if size > MAX_BYTES:
                    raise MakingError("gave too much")
                if time.monotonic() > limit:
                    raise MakingError(f"was not done within {voice.timeout:g} s")
    except urllib.error.HTTPError as exc:
        with exc:
            why = f"answered {exc.code} {_short(str(exc.reason))}".strip()
            raise _Refused(exc.code, why) from None
    except urllib.error.URLError as exc:
        why = getattr(exc.reason, "strerror", None) or exc.reason
        raise MakingError(f"does not answer: {_short(str(why))}") from None
    except TimeoutError:
        raise MakingError(f"does not answer within {voice.timeout:g} s") from None
    except (OSError, ValueError) as exc:
        raise MakingError(_short(str(exc))) from None
    return b"".join(parts)


def _short(text: str) -> str:
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= SHOWN else text[: SHOWN - 1] + "…"
