"""Views Claude publishes (no Qt): Markdown pages a model writes as authoring goes on, shown
formatted in the app's viewer panel, or as their Cypher only, as plain text to edit.

A model publishes the whole page each time (``publish``); each publication is a new version
file, never changed, so the history can be read back. While a page is shown, things happen:
the person selects nodes in the graph, runs a query, switches the panel to Cypher text and
edits it. Those are kept as events, and ``read`` gives them to the model with the person's
text, so its next page answers them. Nothing is pushed into a conversation: the model reads
the view when it takes its turn.

Where versions go: with a work item, ``<work item>/views/<name>/v<n>-<hex>.md`` (kept, can be
committed with it); without, a cache directory for the repository, out of git.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.versioned import now, version_re, write_new

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_ITEM_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+-[0-9a-f]{4}$")
_VERSION_RE = version_re("md")
_CYPHER_RE = re.compile(r"```cypher[^\n]*\n(.*?)```", re.S | re.I)
_STAMP_RE = re.compile(r"\n?<!-- view: .*? -->\s*\Z", re.S)
MAX_EVENTS = 50
MAX_TEXT = 200_000

TEMPLATE = """\
# <the question, in a few words>

<one or two sentences: what the person wants to see, in their words>

## Query
```cypher
MATCH ...
RETURN ...
```

## Parameters
| name | value | why |
|---|---|---|

## What it returns
<columns, the expected shape, a row count if known>

## Schema it relies on
<labels, relationship types and properties used; anything not yet checked>

## Next
<what to try next, or what to look at in the graph>
"""


class ViewError(ValueError):
    pass


@dataclass
class Board:
    """One named view: the version shown, the panel's mode, the person's text and the events
    since the last publication."""

    name: str
    path: Path | None = None
    markdown: str = ""
    title: str = ""
    mode: str = "formatted"  # or "text": the Cypher only, editable
    user_text: str = ""  # what the person typed in text mode ("" when untouched)
    events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def edited(self) -> bool:
        return bool(self.user_text) and self.user_text != cypher_of(self.markdown)


def cypher_of(markdown: str) -> str:
    """The page's ```cypher blocks, one after another; the whole page if it has none."""
    blocks = [b.strip("\n") for b in _CYPHER_RE.findall(markdown)]
    return "\n\n".join(blocks) + "\n" if blocks else markdown


def strip_stamp(text: str) -> str:
    return _STAMP_RE.sub("\n", text)


def cache_root(work_items_dir: Path) -> Path:
    """Where views without a work item go: a cache directory per repository."""
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    key = hashlib.sha1(str(Path(work_items_dir).resolve()).encode()).hexdigest()[:10]
    return base / "qt-graphkit-app" / "views" / key


class Views:
    def __init__(self, work_items_dir: Callable[[], Path]) -> None:
        self.work_items_dir = work_items_dir
        self.boards: dict[str, Board] = {}
        self.active = "cypher"  # the board the panel shows; events go to it

    def board(self, name: str | None = None) -> Board:
        name = name or self.active
        if not NAME_RE.match(name):
            raise ViewError(f"a view name is lower case letters, digits and '-': {name!r}")
        return self.boards.setdefault(name, Board(name))

    def place(self, name: str, work_item: str = "") -> Path:
        if not work_item:
            return cache_root(self.work_items_dir()) / name
        if not _ITEM_RE.match(work_item) or not (self.work_items_dir() / work_item).is_dir():
            raise ViewError(f"no work item {work_item!r}")
        return self.work_items_dir() / work_item / "views" / name

    # ---- a model publishes, then reads -----------------------------------------------------
    def publish(
        self,
        markdown: str,
        name: str = "cypher",
        title: str = "",
        work_item: str = "",
        author: str = "",
        made_with: str = "",
    ) -> dict[str, Any]:
        if not markdown.strip():
            raise ViewError("an empty page")
        if len(markdown) > MAX_TEXT:
            raise ViewError(f"a page is at most {MAX_TEXT} characters")
        if "-->" in f"{title}{author}{made_with}":
            raise ViewError("'-->' is not allowed in the title")
        board = self.board(name)
        place = self.place(name, work_item)
        number = 1 + max((int(m.group(1)) for m in _versions(place)), default=0)
        stamp = " · ".join(x for x in (title, now(), author, made_with) if x)
        body = markdown.rstrip("\n") + "\n"
        path = write_new(place, number, "md", f"{body}\n<!-- view: {stamp} -->\n")
        answered = len(board.events)
        board.path, board.markdown, board.title = path, body, title
        board.user_text, board.events = "", []
        self.active = name
        return {"view": name, "version": path.stem, "path": str(path), "events_answered": answered}

    def read(self, name: str | None = None) -> dict[str, Any]:
        board = self.board(name)
        out: dict[str, Any] = {
            "view": board.name,
            "version": board.path.stem if board.path else None,
            "path": str(board.path) if board.path else None,
            "mode": board.mode,
            "markdown": board.markdown,
            "edited": board.edited,
            "user_text": board.user_text if board.edited else "",
            "events": list(board.events),
        }
        if board.path is None:
            out["template"] = TEMPLATE
        return out

    # ---- what happens while it is shown -----------------------------------------------------
    def record(self, kind: str, **detail: Any) -> None:
        """An event for the board shown: ``selection``, ``query``, ``mode``, ``edit``..."""
        board = self.board()
        board.events.append({"at": now(), "kind": kind, **detail})
        del board.events[:-MAX_EVENTS]

    def set_mode(self, mode: str) -> None:
        if mode not in ("formatted", "text"):
            raise ViewError(f"mode is formatted or text, not {mode!r}")
        board = self.board()
        if board.mode != mode:
            board.mode = mode
            self.record("mode", mode=mode)

    def set_user_text(self, text: str) -> None:
        board = self.board()
        before = board.edited
        board.user_text = text[:MAX_TEXT]
        if board.edited and not before:
            self.record("edit", note="the person started editing the Cypher text")

    def history(self, name: str | None = None) -> list[Path]:
        """The versions of the board's page in the place it was last published, oldest first."""
        board = self.board(name)
        if board.path is None:
            return []
        found = [(int(m.group(1)), m.string) for m in _versions(board.path.parent)]
        return [board.path.parent / n for _, n in sorted(found)]


def _versions(place: Path) -> list[re.Match[str]]:
    if not place.is_dir():
        return []
    return [m for f in place.iterdir() if (m := _VERSION_RE.match(f.name))]
