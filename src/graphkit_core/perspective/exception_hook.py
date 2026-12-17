"""The exception hook (D65): near misses of the composite rules, journalled once, for review.

The rules run with no model in the loop (no-model-in-loop). A case they nearly fit, a node the
pattern matched and the gathering left out (a **near miss**), is kept here once, with the rule,
the node and why, and waits for a person or a model to review it (model-on-exception). A review
is ``keep-out`` (right as it is), ``widen-rule`` (the rule should take it; someone changes the
rule) or ``note`` (a remark, still waiting). The host keeps the file under its state; the link
tools ``near_misses`` and ``review_near_miss`` read and review it for the app and agents alike.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from graphkit_core.perspective.compose_rules import NearMiss

REVIEWS = ("keep-out", "widen-rule", "note")
HEAD = (
    "# Near misses of the composite rules, journalled once each, waiting for review (D65).\n"
    "# review: keep-out (right as it is), widen-rule (the rule should take it), or a note.\n"
)


class ExceptionHookError(ValueError):
    pass


class ExceptionHook:
    """A YAML file of near misses, one entry per (rule, node)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def entries(self, waiting: bool = False) -> list[dict[str, Any]]:
        """Every entry, oldest first; ``waiting``: only those no one has settled (a note
        leaves an entry waiting)."""
        if not self.path.is_file():
            return []
        data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        out = list(data.get("near_misses") or [])
        if waiting:
            out = [e for e in out if (e.get("review") or {}).get("verdict") in (None, "note")]
        return out

    def _write(self, entries: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = yaml.safe_dump({"near_misses": entries}, sort_keys=False, allow_unicode=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(HEAD + body, encoding="utf-8")
        tmp.replace(self.path)

    def journal(self, near: Iterable[NearMiss], source: str = "") -> int:
        """Keep each near miss not kept before; returns how many were new."""
        have = self.entries()
        seen = {(e["rule"], e["node"]) for e in have}
        today = dt.date.today().isoformat()
        new = [
            {**n.to_dict(), "source": source, "seen": today, "review": None}
            for n in near
            if (n.rule, n.node) not in seen
        ]
        if new:
            self._write(have + new)
        return len(new)

    def review(
        self, rule: str, node: str, verdict: str, note: str = "", by: str = ""
    ) -> dict[str, Any]:
        """Settle (or remark on) one near miss; returns the entry as it now stands."""
        if verdict not in REVIEWS:
            raise ExceptionHookError(f"a review is one of {', '.join(REVIEWS)}, not {verdict!r}")
        if verdict == "note" and not note.strip():
            raise ExceptionHookError("a note needs its text")
        have = self.entries()
        for e in have:
            if e["rule"] == rule and e["node"] == node:
                notes = list((e.get("review") or {}).get("notes") or [])
                if note.strip():
                    notes.append({"by": by, "text": note.strip()})
                e["review"] = {
                    "verdict": verdict,
                    "by": by,
                    "at": dt.date.today().isoformat(),
                    **({"notes": notes} if notes else {}),
                }
                self._write(have)
                return e
        raise ExceptionHookError(f"no near miss of rule {rule!r} at node {node!r}")
