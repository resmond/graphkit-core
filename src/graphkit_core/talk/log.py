"""What was said, as JSON lines in a file of the app's on this computer.

A line that comes back often is one worth recording. Each entry has the ``time``, the text as
``shown`` and as ``spoken``, the ``voice`` with its ``settings``, and ``key``: a hash of the spoken
text, the same whenever the same words are said. The file stays small (``MAX_BYTES``: the oldest
half goes), is readable by this user only, and is never sent anywhere.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_BYTES = 1_000_000


def spoken_key(spoken: str) -> str:
    return hashlib.sha256(spoken.encode("utf-8")).hexdigest()


def append_line(path: Path, entry: Mapping[str, Any]) -> bool:
    """Add one JSON line to a file that only this user can read; whether it could be written."""
    line = (json.dumps(entry, ensure_ascii=False, default=str) + "\n").encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        with os.fdopen(os.open(path, flags, 0o600), "ab") as f:
            f.write(line)
    except OSError:
        return False
    return True


class Preferences:
    """Which of two voices the person liked better for a line (D42), as JSON lines: the line's
    ``key`` (as in the log), both ``voices``, the ``choice`` and the ``time``."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def add(self, spoken: str, voices: tuple[str, str], choice: str) -> bool:
        return append_line(
            self.path,
            {
                "time": datetime.now(UTC).isoformat(timespec="seconds"),
                "key": spoken_key(spoken),
                "voices": list(voices),
                "choice": choice,
            },
        )


class SpokenLog:
    def __init__(self, path: str | Path, max_bytes: int = MAX_BYTES) -> None:
        self.path, self.max_bytes = Path(path), max_bytes
        self.extra: dict[str, Any] = {}  # on every line (a host's tag)

    def add(self, shown: str, spoken: str, voice: str, settings: Mapping[str, Any]) -> None:
        """Quietly skipped when the file cannot be written: speech matters more."""
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
            "shown": shown,
            "spoken": spoken,
            "voice": voice,
            "settings": dict(settings),
            "key": spoken_key(spoken),
        }
        self.write(entry)

    def write(self, entry: dict[str, Any]) -> None:
        entry = entry | self.extra
        size = len(json.dumps(entry, ensure_ascii=False).encode("utf-8")) + 1
        with contextlib.suppress(OSError):
            if self.path.exists() and self.path.stat().st_size + size > self.max_bytes:
                self._shorten()
        append_line(self.path, entry)

    def _shorten(self) -> None:
        """Keep the newest half, from a whole line on."""
        data = self.path.read_bytes()[-(self.max_bytes // 2) :]
        tmp = self.path.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(data[data.find(b"\n") + 1 :])
        os.replace(tmp, self.path)
