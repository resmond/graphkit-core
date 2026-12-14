"""Voices a person adds in their settings, beside this computer's own (qt-graphkit D42): data, any
number, of two generic kinds. Each turns a text into an audio file, which is kept and played
(``recordings``, ``players``)::

    voice_order = ["narrator", "workshop"]   # who speaks first; the next one when it cannot

    [voices.narrator]
    title = "Narrator"                       # the name shown
    kind = "command"
    command = ["~/bin/narrate", "--voice", "warm"]
    remote = true                            # the text leaves this computer (or your network)
    paid = true
    monthly_characters = 20000               # no more than this in a month; 0: no limit

    [voices.workshop]
    kind = "http"
    url = "http://127.0.0.1:8880"            # POST <url>/v1/audio/speech
    voice = "one"
    remote = false
    settings = { model = "small" }

- ``command``: a list of arguments, run without a shell. The text is on its standard input, in
  UTF-8; it writes one audio file (WAV or MP3) to its standard output. If it fails it ends with
  another code than 0, and the last line on its standard error says why.
- ``http``: an OpenAI-style speech server. The body is JSON with ``input``, ``voice``,
  ``response_format`` ("wav") and the voice's ``settings``. No key can be given: a service that
  needs one is reached by a command, which keeps the key to itself.

``remote`` left out counts as true: such a voice is only ever given text that an agent wrote to be
spoken. ``slow_after``: seconds until the next voice speaks instead (what this one is making is
still kept for the next time); ``timeout``: seconds until it is ended.

``settings`` holds whatever changes how the voice sounds. With the voice's name and the text it
tells one recording from another, as do a command's arguments and a server's ``voice``. Where the
command or the server is does not, so either can move without anything being made again.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

COMMAND, HTTP = KINDS = ("command", "http")
COMPUTER = "computer"  # this computer's own voice: the last one in every order
COMPUTER_TITLE = "This computer"
SLOW_AFTER, TIMEOUT = 6.0, 60.0  # s
_KEYS = {
    "title",
    "kind",
    "command",
    "url",
    "voice",
    "remote",
    "paid",
    "monthly_characters",
    "slow_after",
    "timeout",
    "settings",
}


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _seconds(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 < value <= 600


@dataclass(frozen=True)
class VoiceConfig:
    """One voice of the settings. One that is not set up right stays in the list and says what is
    wrong (``problem``), so a slip in one voice does not cost the person their other settings."""

    name: str
    data: Mapping[str, Any] = field(default_factory=dict)  # as written, kept when saved again
    title: str = ""
    kind: str = ""
    command: tuple[str, ...] = ()
    url: str = ""
    voice: str = ""
    remote: bool = True
    paid: bool = False
    monthly_characters: int = 0
    slow_after: float = SLOW_AFTER
    timeout: float = TIMEOUT
    problem: str = ""

    @classmethod
    def from_mapping(cls, name: str, data: Any) -> VoiceConfig:
        if not isinstance(data, Mapping):
            return cls(name, {}, name, problem="it is not a table of settings")
        command = data.get("command", ())
        listed = isinstance(command, list) and all(isinstance(c, str) for c in command)
        url = data.get("url", "")
        flags = {"remote": data.get("remote", True), "paid": data.get("paid", False)}
        limit = data.get("monthly_characters", 0)
        slow, timeout = data.get("slow_after", SLOW_AFTER), data.get("timeout", TIMEOUT)
        kind = data.get("kind", "")
        wrong = ""
        if name == COMPUTER:
            wrong = f"{COMPUTER!r} is this computer's own voice: choose another name"
        elif kind not in KINDS:
            wrong = f"kind is one of {', '.join(KINDS)}"
        elif kind == COMMAND and not (listed and command and command[0].strip()):
            wrong = "command is a list of words: the program, then its arguments"
        elif kind == HTTP and not _web(url):
            wrong = "url is the server's address, with http:// or https://"
        elif not all(isinstance(v, bool) for v in flags.values()):
            wrong = "remote and paid are true or false"
        elif not _whole(limit) or limit < 0:
            wrong = "monthly_characters is a whole number; 0 is no limit"
        elif not (_seconds(slow) and _seconds(timeout)):
            wrong = "slow_after and timeout are seconds, at most 600"
        elif not isinstance(data.get("settings", {}), Mapping):
            wrong = "settings is a table"
        title = str(data.get("title", "")).strip() or name
        if wrong:
            return cls(name, dict(data), title, problem=wrong)
        return cls(
            name,
            dict(data),
            title,
            kind,
            tuple(command) if listed else (),
            str(url).rstrip("/").removesuffix("/v1"),
            str(data.get("voice", "")),
            flags["remote"],
            flags["paid"],
            limit,
            float(slow),
            float(timeout),
        )

    @property
    def unknown(self) -> list[str]:
        """Keys this version does not know; they are kept, and change nothing."""
        return sorted(set(self.data) - _KEYS)

    @property
    def settings(self) -> dict[str, Any]:
        """What makes it sound as it does: part of a recording's key."""
        own = self.data.get("settings", {})
        out: dict[str, Any] = {"settings": dict(own)} if own else {}
        if self.kind == COMMAND:  # a program or file that moved is still the same one
            out["command"] = [Path(c).name if "/" in c else c for c in self.command]
        elif self.voice:
            out["voice"] = self.voice
        return out

    @property
    def extra(self) -> dict[str, Any]:
        return dict(self.data.get("settings", {}))

    def arguments(self) -> list[str]:
        return [os.path.expanduser(c) if c.startswith("~/") else c for c in self.command]

    def missing(self) -> str:
        """Why it cannot be asked now; quick, and nothing is started or sent."""
        if self.problem:
            return f"is not set up: {self.problem}"
        if self.kind == COMMAND and not shutil.which(program := self.arguments()[0]):
            return f"is missing: no program {Path(program).name}"
        return ""


def _web(url: Any) -> bool:
    try:
        parts = urlsplit(url) if isinstance(url, str) else None
        return bool(parts and parts.scheme in ("http", "https") and parts.hostname)
    except ValueError:
        return False


def read_voices(data: Any) -> dict[str, VoiceConfig]:
    """``[voices.<name>]`` of the settings."""
    if not isinstance(data, Mapping):
        return {}
    return {str(n): VoiceConfig.from_mapping(str(n), v) for n, v in data.items()}


def read_order(data: Any, voices: Mapping[str, VoiceConfig]) -> tuple[str, ...]:
    """The names to try, first to last, without this computer's (always the last). A name that no
    voice has is left out; with no list at all, every voice in the order it is written."""
    names = list(voices) if data is None else data if isinstance(data, list) else []
    known = set(voices) - {COMPUTER}
    return tuple(dict.fromkeys(n for n in names if isinstance(n, str) and n in known))


def settings_text(settings: Mapping[str, Any]) -> str:
    """The same text for the same settings, whatever their order."""
    return json.dumps(settings, sort_keys=True, ensure_ascii=False, default=str)
