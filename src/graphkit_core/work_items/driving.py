"""Who is driving a work item (no Qt): an advisory lease, so two agents do not pursue
conflicting intents in the same work item.

A driver claims a work item with what it is doing (its intent) for a while (``MINUTES``); the
claim is one small file, ``<work item>/driving.yaml``, kept out of git by the work items
directory's ``.gitignore``. Claiming again renews it. Another driver's live claim is refused
unless taken over on purpose (``take_over``: the person said so); an expired claim is nobody's.
Nothing else checks the lease: writes stay possible, the files stay safe (immutable versions),
and the marker only says who is at work, for people and models to see::

    who: Claude Code (claude-opus-5-5) - FreeCAD-importcsg-31390
    intent: Reproduce #31390 and write failing tests
    since: 2026-12-07T15:02:11-06:00
    until: 2026-12-07T17:02:11-06:00
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

FILE = "driving.yaml"
GITIGNORE_LINE = f"/*/{FILE}"
MINUTES = 120  # a claim's default length; claiming again renews it
MAX_MINUTES = 24 * 60


class DrivingError(ValueError):
    """A claim that cannot be made or released."""


@dataclass(frozen=True)
class Driver:
    who: str
    intent: str
    since: str
    until: str

    def live(self, at: dt.datetime | None = None) -> bool:
        return _time(self.until) > (at or _now())

    def describe(self) -> dict[str, Any]:
        return {"who": self.who, "intent": self.intent, "since": self.since, "until": self.until}


def _now() -> dt.datetime:
    return dt.datetime.now().astimezone().replace(microsecond=0)


def _time(text: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(text)
    return t if t.tzinfo else t.astimezone()


class Driving:
    """The driving markers of the work items under ``root``."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, item_id: str) -> Path:
        d = self.root / item_id
        if not d.is_dir() or "/" in item_id or item_id.startswith("."):
            raise DrivingError(f"no work item {item_id!r}")
        return d / FILE

    def current(self, item_id: str) -> Driver | None:
        """The live claim on a work item, or None (none, expired or unreadable)."""
        path = self.root / item_id / FILE
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            driver = Driver(*(str(data[k]) for k in ("who", "intent", "since", "until")))
            return driver if driver.live() else None
        except (OSError, TypeError, KeyError, ValueError, yaml.YAMLError):
            return None

    def claim(
        self,
        item_id: str,
        who: str,
        intent: str,
        minutes: int = MINUTES,
        take_over: bool = False,
    ) -> Driver:
        """Claim (or renew) a work item for ``who``; refused while another driver's claim is
        live, unless ``take_over``."""
        who, intent = who.strip(), " ".join(intent.split())
        if not who or not intent:
            raise DrivingError("a claim needs who is driving and their intent")
        if not 1 <= minutes <= MAX_MINUTES:
            raise DrivingError(f"minutes is 1 to {MAX_MINUTES}")
        path = self._path(item_id)
        held = self.current(item_id)
        if held is not None and held.who != who and not take_over:
            raise DrivingError(
                f"{held.who} is driving until {held.until}: {held.intent}. Work alongside, "
                "wait, or take over only if the person says so."
            )
        start = _now()
        since = held.since if held is not None and held.who == who else start.isoformat()
        driver = Driver(who, intent, since, (start + dt.timedelta(minutes=minutes)).isoformat())
        self.ensure_gitignore()
        path.write_text(yaml.safe_dump(driver.describe(), sort_keys=False), encoding="utf-8")
        return driver

    def release(self, item_id: str, who: str) -> bool:
        """Drop ``who``'s claim; False when they held none (another driver's stays)."""
        path = self._path(item_id)
        held = self.current(item_id)
        if held is not None and held.who != who.strip():
            raise DrivingError(f"{held.who} is driving, not {who.strip()}")
        if path.exists():
            path.unlink()
        return held is not None

    def ensure_gitignore(self) -> Path:
        """The work items directory's .gitignore keeps every marker out of git."""
        path = self.root / ".gitignore"
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if GITIGNORE_LINE not in text.splitlines():
            head = "" if not text or text.endswith("\n") else "\n"
            note = "# who is driving a work item: a lease on this machine (qt-graphkit-app)\n"
            path.write_text(text + head + note + GITIGNORE_LINE + "\n", encoding="utf-8")
        return path
