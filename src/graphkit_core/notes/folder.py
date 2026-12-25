"""Where quick notes and super-notes are kept: one folder per person.

``$GRAPHKIT_NOTES``, else ``$XDG_DATA_HOME/qt-graphkit-app/notes`` (``~/.local/share/...``):
what the person wrote, which cannot be worked out again. In it:

- ``notes.jsonl``: the queue (``quick.Queue``);
- ``pictures/<note>.png``: the window as it was when the note was opened;
- ``mood.json``: the development mood of the day (``mood``);
- ``super/statement.json``: the statement in progress (it survives a restart);
- ``super/exceptions.jsonl``: what a rule could not decide, and how it was settled;
- ``super/repeat-back.md``: the repeat-back the panel shows ("Ready" until it is written);
- ``super/view.json``: the person's type size in super-notes.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from graphkit_core.notes.quick import PICTURES, Queue
from graphkit_core.notes.statement import Exceptions, Statement

MOODS = ("work-product", "toolbuilding", "exploration")


def default_folder() -> Path:
    env = os.environ.get("GRAPHKIT_NOTES")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "qt-graphkit-app" / "notes"


@dataclass(frozen=True)
class Folder:
    path: Path

    @property
    def queue(self) -> Queue:
        return Queue(self.path / "notes.jsonl")

    @property
    def pictures(self) -> Path:
        return self.path / PICTURES

    # ---- the development mood: agreed when work begins, not a switch in the app
    @property
    def mood_path(self) -> Path:
        return self.path / "mood.json"

    def mood(self, now: datetime | None = None) -> str:
        """What was agreed today; "" when nothing was."""
        now = now or datetime.now().astimezone()
        try:
            data = json.loads(self.mood_path.read_text(encoding="utf-8"))
            since = datetime.fromisoformat(data["since"])
            return data["mood"] if since.date() == now.date() and data["mood"] in MOODS else ""
        except (OSError, ValueError, TypeError, KeyError):
            return ""

    def set_mood(self, mood: str, now: datetime | None = None) -> None:
        if mood not in MOODS:
            raise ValueError(f"a mood is one of {', '.join(MOODS)}, not {mood!r}")
        now = now or datetime.now().astimezone()
        self.path.mkdir(parents=True, exist_ok=True)
        kept = {"mood": mood, "since": now.isoformat(timespec="seconds")}
        self.mood_path.write_text(json.dumps(kept), encoding="utf-8")

    @property
    def super(self) -> Path:
        return self.path / "super"

    @property
    def statement_path(self) -> Path:
        return self.super / "statement.json"

    @property
    def repeat_back(self) -> Path:
        return self.super / "repeat-back.md"

    @property
    def exceptions(self) -> Exceptions:
        return Exceptions(self.super / "exceptions.jsonl")

    @property
    def view_path(self) -> Path:
        return self.super / "view.json"

    def statement(self) -> Statement:
        """The statement in progress (a new one if there is none, or it cannot be read)."""
        try:
            return Statement.from_json(json.loads(self.statement_path.read_text()))
        except (OSError, ValueError, TypeError):
            return Statement()

    def keep(self, s: Statement) -> None:
        self.super.mkdir(parents=True, exist_ok=True)
        self.statement_path.write_text(json.dumps(s.to_json(), indent=1), encoding="utf-8")

    def type_size(self) -> float:
        try:
            return float(json.loads(self.view_path.read_text()).get("k", 1.0))
        except (OSError, ValueError, TypeError, AttributeError):
            return 1.0

    def keep_type_size(self, k: float) -> None:
        self.super.mkdir(parents=True, exist_ok=True)
        self.view_path.write_text(json.dumps({"k": k}), encoding="utf-8")

    def repeat_back_text(self) -> str:
        try:
            return self.repeat_back.read_text(encoding="utf-8")
        except OSError:
            return ""
