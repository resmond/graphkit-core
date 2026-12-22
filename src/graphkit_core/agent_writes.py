"""Agent writes (no Qt): what a model wrote from Claude Code, for the app to show and keep.

A write from Claude Code (``host-agent``, through the MCP bridge) is approved in Claude Code's
own prompt; graphkit does not ask again (Approved writes, the owner 2026-12-22). So the person
still sees each one, the core records it here and tells the app as it happens
(``present.write``); the app shows it, and reads the log when it opens (``AgentWrites.recent``).

The log is one JSON line per write in the user's state directory, beside the core's session
file (``<key>.writes.jsonl``), never in the work items directory (it is about this machine's
sessions, not the work). An entry says when, which tool, who (the chat backend, and the work
item's driver if one has claimed it), the work item, a few short arguments (a title, a name;
never a body or a material's text) and whether the call failed. The file is cut back to its last
``KEEP`` entries when it grows past twice that.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from graphkit_core.projection.session import directory_key, state_dir
from graphkit_core.versioned import now
from graphkit_core.work_items.driving import Driving

KEEP = 500
SHOWN_ARGS = ("title", "name", "intent", "kind", "matrix", "run", "lens", "result")
CUT = 80  # characters kept of one argument


def summary(args: Mapping[str, Any]) -> dict[str, str]:
    """The arguments a person recognises a write by, cut short; bodies and texts left out."""
    out = {}
    for k in SHOWN_ARGS:
        v = args.get(k)
        if isinstance(v, str | int | float) and not isinstance(v, bool) and str(v).strip():
            text = " ".join(str(v).split())
            out[k] = text if len(text) <= CUT else text[: CUT - 3] + "..."
    return out


def work_item_of(args: Mapping[str, Any], root: Path) -> str:
    """The work item a write is about: its ``id`` or ``work_item`` argument, if one exists."""
    for k in ("work_item", "id"):
        v = args.get(k)
        if (
            isinstance(v, str)
            and v
            and "/" not in v
            and not v.startswith(".")
            and (root / v).is_dir()
        ):
            return v
    return ""


class AgentWrites:
    def __init__(self, work_items_dir: Path, directory: Path | None = None) -> None:
        self.work_items_dir = Path(work_items_dir)
        self.file = (
            directory or state_dir()
        ) / f"{directory_key(self.work_items_dir)}.writes.jsonl"
        self._lock = threading.Lock()

    def entry(
        self, tool: str, args: Mapping[str, Any], who: str, error: str = ""
    ) -> dict[str, Any]:
        """What one write says, before it is kept."""
        item = work_item_of(args, self.work_items_dir)
        driver = Driving(self.work_items_dir).current(item) if item else None
        out: dict[str, Any] = {"at": now(), "tool": tool, "who": who}
        if item:
            out["work_item"] = item
        if driver is not None:
            out["driver"] = driver.who
        if shown := summary(args):
            out["args"] = shown
        if error:
            out["error"] = " ".join(error.split())[:200]
        return out

    def record(self, entry: Mapping[str, Any]) -> None:
        line = json.dumps(dict(entry), ensure_ascii=False)
        with self._lock:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with self.file.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            lines = self.file.read_text(encoding="utf-8").splitlines()
            if len(lines) > 2 * KEEP:
                self.file.write_text("\n".join(lines[-KEEP:]) + "\n", encoding="utf-8")

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """The last ``limit`` writes, newest first (unreadable lines skipped)."""
        try:
            lines = self.file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in reversed(lines):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict):
                out.append(e)
            if len(out) >= limit:
                break
        return out


def line(entry: Mapping[str, Any]) -> str:
    """One write as a person reads it, for a notice or a list row:
    ``Claude Code (MCP bridge) wrote create_work_item "Pad" in w1 (failed: no room)``."""
    shown = entry.get("args") or {}
    what = next((str(shown[k]) for k in ("title", "name", "intent") if shown.get(k)), "")
    text = f"{entry.get('who') or 'An agent'} wrote {entry.get('tool', '?')}"
    text += f' "{what}"' if what else ""
    text += f" in {entry['work_item']}" if entry.get("work_item") else ""
    return text + (f" (failed: {entry['error']})" if entry.get("error") else "")
