"""Verdicts on a proposed change (D45): a person's recommendation, one line each, in
``<folder>/reviews/<name>/<date>-<who>.jsonl``. Nothing is merged, and no line is ever changed or
taken away: a later one by the same person stands.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from graphkit_core.exhibit.change import Change
from graphkit_core.exhibit.comments import PERSON, Author
from graphkit_core.review.steps import Walk
from graphkit_core.review.subject import ProposedChange, ReviewError

APPROVED, REQUESTED, COMMENTED = "approved", "changes-requested", "commented"
MAX_NOTE = 4000


@dataclass(frozen=True)
class Verdict:
    """What may be decided: what its button says, what that means, whether it needs a note."""

    name: str
    says: str
    means: str
    needs_note: bool
    past: str  # "Approved by Ada"


VERDICTS = {
    v.name: v
    for v in (
        Verdict(APPROVED, "Approve", "You recommend this change as it is.", False, "Approved"),
        Verdict(
            REQUESTED,
            "Request changes",
            "Something has to change first. Say what in the note.",
            True,
            "Changes requested",
        ),
        Verdict(
            COMMENTED,
            "Comment",
            "Neither for nor against. Say what in the note.",
            True,
            "Commented",
        ),
    )
}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class VerdictStore:
    root: Path  # the folder of the review files
    now: Callable[[], str] = field(default=_now, repr=False)

    def folder(self, name: str) -> Path:
        return Path(self.root).expanduser() / "reviews" / name

    def add(
        self,
        subject: ProposedChange,
        change: Change,
        verdict: str,
        note: str,
        reviewer: Author,
        walk: Walk,
        extra: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write a person's verdict (ReviewError: why not)."""
        if reviewer.kind != PERSON:
            raise ReviewError("only a person gives a verdict")
        if verdict not in VERDICTS:
            raise ReviewError(f"a verdict is one of {', '.join(VERDICTS)}, not {verdict!r}")
        note = note.strip()
        if VERDICTS[verdict].needs_note and not note:
            raise ReviewError(f"{VERDICTS[verdict].says}: first say what, in the note")
        if len(note) > MAX_NOTE:
            raise ReviewError(f"the note has {len(note)} characters, at most {MAX_NOTE}")
        at = self.now()
        record = {
            "subject": subject.name,
            "kind": "change",
            "title": subject.title,
            "project": subject.project,
            "base": change.base,
            "head": change.head,
            "diff": change.fingerprint,
            "verdict": verdict,
            "note": note,
            "reviewer": reviewer.name,
            "at": at,
            "order": walk.order,
            "seen": list(walk.seen),
            "not_seen": walk.not_seen,
        } | dict(extra or {})
        who = re.sub(r"[^A-Za-z0-9_-]+", "-", reviewer.name).strip("-") or "person"
        folder = self.folder(subject.name)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{at[:10]}-{who}.jsonl"
        line = json.dumps(record, ensure_ascii=False) + "\n"
        flags = os.O_RDWR | os.O_CREAT | os.O_APPEND
        with os.fdopen(os.open(path, flags, 0o644), "r+b", buffering=0) as f:
            size = os.fstat(f.fileno()).st_size
            if size and os.pread(f.fileno(), 1, size - 1) != b"\n":
                line = "\n" + line  # the last write was cut off: do not join its line
            f.write(line.encode("utf-8", errors="replace"))
        return record

    def of(self, name: str) -> list[dict[str, Any]]:
        """Every verdict on a subject, oldest first; a line that cannot be read is left out."""
        found = []
        for path in sorted(self.folder(name).glob("*.jsonl")):
            try:
                lines = path.read_text(encoding="utf-8").split("\n")
            except (OSError, UnicodeDecodeError):
                continue
            for line in lines:
                try:
                    record = json.loads(line) if line.strip() else None
                except ValueError:
                    continue
                if isinstance(record, dict) and record.get("verdict") in VERDICTS:
                    found.append(record)
        return sorted(found, key=lambda r: str(r.get("at", "")))
