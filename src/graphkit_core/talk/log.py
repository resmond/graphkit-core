"""What was said, as JSON lines in a file of the app's on this computer.

A line that comes back often is one worth recording. Each entry has the ``time``, the text as
``shown`` and as ``spoken``, the ``voice`` with its ``settings``, and ``key``: a hash of the spoken
text, the same whenever the same words are said. The file stays small (``MAX_BYTES``: the oldest
half goes), is readable by this user only, and is never sent anywhere.
"""

from __future__ import annotations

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


class SpokenLog:
    def __init__(self, path: str | Path, max_bytes: int = MAX_BYTES) -> None:
        self.path, self.max_bytes = Path(path), max_bytes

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
        line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size + len(line) > self.max_bytes:
                self._shorten()
            with os.fdopen(
                os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "ab"
            ) as f:
                f.write(line)
        except OSError:
            pass

    def _shorten(self) -> None:
        """Keep the newest half, from a whole line on."""
        data = self.path.read_bytes()[-(self.max_bytes // 2) :]
        tmp = self.path.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(data[data.find(b"\n") + 1 :])
        os.replace(tmp, self.path)
