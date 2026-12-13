"""The library of recordings (qt-graphkit D42): nothing that a voice of the settings said is made
twice.

A folder of the host's, readable by this user only:

- ``recordings/<key>.wav`` (or ``.mp3``): the key is a hash of the spoken text, the voice's name and
  the voice's own settings. The pace is not part of it: it is applied when the recording is played.
- ``index.jsonl``: one line for each recording: text, voice, characters, when it was made, how long
  that took, and when each word is said if the voice tells (``words``, D53).
- ``sent.jsonl``: one line for each request, written *before* it goes out, so the count of
  characters per voice and month is never less than what was sent. A month is UTC's.

Recordings may have cost money, so **nothing here is deleted by itself**. The library has a size it
should stay under (``max_bytes``). Past it there is a ``warning``, and what voices without ``paid``
make is played and then dropped; a paid voice's recordings are kept all the same. ``delete_free``
is for the person, and leaves the paid ones.

Lines are only ever added, so two windows can use one library.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from graphkit_core.talk.log import append_line
from graphkit_core.talk.timing import Word, read_words
from graphkit_core.talk.voices import VoiceConfig, settings_text

MAX_BYTES = 500_000_000


def recording_key(text: str, voice: str, settings: Mapping[str, Any]) -> str:
    whole = json.dumps([text, voice, settings_text(settings)], ensure_ascii=False)
    return hashlib.sha256(whole.encode("utf-8")).hexdigest()


def month_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


@dataclass(frozen=True)
class Recording:
    key: str
    path: Path
    text: str
    voice: str
    characters: int
    paid: bool
    made: str
    seconds: float
    words: tuple[Word, ...] = ()  # when each is said (``timing``); none: the voice did not tell


@dataclass(frozen=True)
class VoiceUse:
    """What one voice was sent and has made."""

    name: str
    voice: VoiceConfig | None
    sent: dict[str, int]  # characters by month, this month first
    limit: int
    recordings: int
    why: str  # it does not speak now


def last_months(count: int = 3) -> list[str]:
    """``2026-12``, ``2026-11``...: this month first."""
    year, month = (int(x) for x in month_now().split("-"))
    at = year * 12 + month - 1
    return [f"{(at - i) // 12:04d}-{(at - i) % 12 + 1:02d}" for i in range(count)]


class _Lines:
    """A file of JSON lines, read again only when it changed."""

    def __init__(self, path: Path) -> None:
        self.path, self._seen, self.entries = path, (0, 0), []

    def read(self) -> list[dict[str, Any]]:
        try:
            stat = self.path.stat()
            now = (stat.st_mtime_ns, stat.st_size)
            if now != self._seen:
                rows = []
                for line in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue  # cut off by a crash: the rest counts
                    if isinstance(row, dict):
                        rows.append(row)
                self.entries, self._seen = rows, now
        except FileNotFoundError:
            self.entries, self._seen = [], (0, 0)
        except OSError:
            pass  # what was read before
        return self.entries


class Recordings:
    def __init__(self, folder: str | Path, max_bytes: int = MAX_BYTES) -> None:
        self.folder, self.max_bytes = Path(folder), max_bytes
        self._index = _Lines(self.folder / "index.jsonl")
        self._sent = _Lines(self.folder / "sent.jsonl")
        self._lock = threading.RLock()  # recordings come in on threads of their own
        self._spare: dict[str, Recording] = {}  # not in the library: gone when the app ends
        self._spare_folder: tempfile.TemporaryDirectory | None = None

    # ---- what there is ---------------------------------------------------------------------
    def all(self) -> dict[str, Recording]:
        with self._lock:
            found = {}
            for e in self._index.read():
                try:
                    name = os.path.basename(str(e["file"]))
                    found[str(e["key"])] = Recording(
                        str(e["key"]),
                        self.folder / "recordings" / name,
                        str(e["text"]),
                        str(e["voice"]),
                        int(e["characters"]),
                        bool(e.get("paid")),
                        str(e.get("made", "")),
                        float(e.get("seconds", 0)),
                        read_words(e.get("words")),
                    )
                except (KeyError, TypeError, ValueError):
                    continue
            return found

    def find(self, text: str, voice: VoiceConfig) -> Recording | None:
        key = recording_key(text, voice.name, voice.settings)
        with self._lock:
            got = self.all().get(key) or self._spare.get(key)
        return got if got is not None and got.path.is_file() else None

    def size(self) -> int:
        try:
            with os.scandir(self.folder / "recordings") as files:
                return sum(f.stat().st_size for f in files if f.is_file())
        except OSError:
            return 0

    def warning(self) -> str:
        """Empty while the library is within its size."""
        if (size := self.size()) <= self.max_bytes:
            return ""
        return (
            f"The recordings take {size / 1e6:.0f} MB, more than the {self.max_bytes / 1e6:.0f} MB "
            "they should. None was deleted. New ones are kept only for voices that cost money."
        )

    # ---- what was sent ---------------------------------------------------------------------
    def sent(self) -> dict[str, dict[str, int]]:
        """Characters sent: by month (``2026-12``), then by voice."""
        out: dict[str, dict[str, int]] = {}
        with self._lock:
            for e in self._sent.read():
                month, voice, n = str(e.get("time", ""))[:7], e.get("voice"), e.get("characters")
                if isinstance(voice, str) and isinstance(n, int):
                    by = out.setdefault(month, {})
                    by[voice] = by.get(voice, 0) + n
        return out

    def over_limit(self, voice: VoiceConfig, characters: int) -> bool:
        limit = voice.monthly_characters
        if not limit:
            return False
        return self.sent().get(month_now(), {}).get(voice.name, 0) + characters > limit

    def count(self, voice: VoiceConfig, text: str) -> str:
        """Before a request goes out: counts it, or says why it may not go."""
        with self._lock:
            if self.over_limit(voice, len(text)):
                return "is over its limit for this month"
            entry = {"time": _now(), "voice": voice.name, "characters": len(text)}
            kept = append_line(self.folder / "sent.jsonl", entry)
            if not kept and (voice.paid or voice.monthly_characters):
                return "was not asked: the count of characters cannot be written"
        return ""

    def use(self, voices: Mapping[str, VoiceConfig], order: Sequence[str]) -> list[VoiceUse]:
        """For the person: every voice of the settings, and one that was sent something before."""
        sent, kept = self.sent(), self.all().values()
        names = list(dict.fromkeys([*order, *voices, *(v for by in sent.values() for v in by)]))
        months = last_months()
        out = []
        for name in names:
            voice = voices.get(name)
            limit = voice.monthly_characters if voice is not None else 0
            used = {m: sent.get(m, {}).get(name, 0) for m in months}
            why = "no longer in the settings" if voice is None else voice.missing()
            if not why and limit and used[months[0]] >= limit:
                why = "is over its limit for this month"
            count = sum(r.voice == name and r.path.is_file() for r in kept)
            out.append(VoiceUse(name, voice, used, limit, count, why))
        return out

    # ---- changes ---------------------------------------------------------------------------
    def add(
        self,
        text: str,
        voice: VoiceConfig,
        data: bytes,
        kind: str,
        seconds: float,
        words: Sequence[Word] = (),
    ) -> Recording:
        """Keep a recording. Past the library's size one that cost nothing is kept only until
        the app ends."""
        key, made = recording_key(text, voice.name, voice.settings), _now()
        name = f"{key}.{kind}"

        def recording(path: Path) -> Recording:
            paid, count = voice.paid, len(text)
            return Recording(key, path, text, voice.name, count, paid, made, seconds, tuple(words))

        with self._lock:
            keep = voice.paid or self.size() + len(data) <= self.max_bytes
            if keep:
                try:
                    path = self.folder / "recordings" / name
                    _write(path, data)
                    entry = {
                        "key": key,
                        "file": name,
                        "text": text,
                        "voice": voice.name,
                        "settings": voice.settings,
                        "characters": len(text),
                        "bytes": len(data),
                        "paid": voice.paid,
                        "made": made,
                        "seconds": round(seconds, 2),
                    }
                    if words:
                        entry["words"] = [list(w) for w in words]
                    if append_line(self.folder / "index.jsonl", entry):
                        return recording(path)
                except OSError:
                    pass  # a full disk: it can still be played once
            if self._spare_folder is None:
                self._spare_folder = tempfile.TemporaryDirectory(prefix="recordings-")
            path = Path(self._spare_folder.name) / name
            _write(path, data)
            got = self._spare[key] = recording(path)
            return got

    def delete_free(self) -> int:
        """The person's: delete the recordings of voices that cost nothing. How many went."""
        with self._lock:
            gone = [r for r in self.all().values() if not r.paid]
            for r in gone:
                r.path.unlink(missing_ok=True)  # its line stays: what is missing is made again
            return len(gone)

    def close(self) -> None:
        if self._spare_folder is not None:
            self._spare_folder.cleanup()
            self._spare_folder, self._spare = None, {}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(data)
    os.replace(tmp, path)
