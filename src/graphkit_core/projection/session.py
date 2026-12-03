"""The state the projections share, for one work items directory (proposal B: the core holds it).

- **A version number.** It goes up whenever something a panel shows changes: a write, or a new
  target. Every projection carries it; events carry the version they were made against.
- **The target work item**, where new materials go. It used to live in each VS Code window; now
  every window and Claude see the same one. It is kept across restarts of the core in
  ``$XDG_STATE_HOME/graphkit-core/<key>.json`` (``~/.local/state``), outside the repository: it
  is the person's choice, not the project's.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable
from pathlib import Path


def directory_key(work_items_dir: Path) -> str:
    """A short name for a work items directory (lock and state files are named after it)."""
    return hashlib.sha1(str(Path(work_items_dir).resolve()).encode()).hexdigest()[:16]


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "graphkit-core"


class SessionState:
    def __init__(self, work_items_dir: Path, directory: Path | None = None) -> None:
        self.work_items_dir = Path(work_items_dir)
        self.file = (directory or state_dir()) / f"{directory_key(self.work_items_dir)}.json"
        self.version = 1
        self._lock = threading.Lock()
        self._target = self._load().get("target") or None
        self.on_change: Callable[[int], None] = lambda version: None

    @property
    def target(self) -> str | None:
        return self._target

    def set_target(self, item_id: str | None) -> int:
        """Make ``item_id`` the target (None: no target); returns the new version."""
        with self._lock:
            if item_id == self._target:
                return self.version
            self._target = item_id or None
            self._save()
        return self.bump()

    def bump(self) -> int:
        """Something shown has changed: a new version, announced through ``on_change``."""
        with self._lock:
            self.version += 1
            version = self.version
        self.on_change(version)
        return version

    def _load(self) -> dict[str, str]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self) -> None:
        data = {"work_items_dir": str(self.work_items_dir), "target": self._target}
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.file)
        except OSError:
            pass  # kept in memory; only a restart forgets it
