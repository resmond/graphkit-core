"""Comments: saved notes on places in an exhibit, kept apart from the thing (stand-off).

A comment is not a mark (a number on the screen, for now) and not a verdict (a decision on a
claim). It holds the place, the text that stood there with a line or two around it, the
exhibit's revision and fingerprint, who wrote it (a person, or an agent and which), when, what it
is for, its state and the replies.

**Files.** One JSONL file per commented file, under a folder the host names (this user's own, and
readable by them alone): ``<root>/<project>/<file name>-<hash of its path>.jsonl``. Each line is
one event (added, edited, answered, state changed); nothing is ever rewritten or deleted, so
what a comment said before stays readable in the file.

**Who may do what.** Anyone may add and answer. Only the person edits, resolves, drops and opens
again, and an agent's words are never edited by anyone: they stay what the agent said.

**When the code changed** (``find_again``): the same text with the same lines around it, or the
only place nearby with that text. Anything less certain leaves the comment **detached**, with the
reason. It is never moved on a guess.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from graphkit_core.exhibit.model import Exhibit, Origin, fingerprint
from graphkit_core.exhibit.places import Lines, PlaceError, parse_place

PERSON, AGENT = "person", "agent"
PURPOSES = ("comment", "question", "change", "doubt", "praise")
OPEN, ANSWERED, RESOLVED, DROPPED = "open", "answered", "resolved", "dropped"
STATES = (OPEN, ANSWERED, RESOLVED, DROPPED)
LIVE = (OPEN, ANSWERED)  # shown unless someone asks for all
CONTEXT = 2  # lines kept before and after the place, to know it again
NEAR = 300  # lines: how far the text alone, without the lines around it, may have moved
MAX_TEXT = 4000
MAX_QUOTE = 60  # lines of the place kept


class CommentError(ValueError):
    """What cannot be done with a comment, in words for a person or an agent."""


@dataclass(frozen=True)
class Author:
    name: str
    kind: str = PERSON

    def __post_init__(self) -> None:
        if self.kind not in (PERSON, AGENT):
            raise CommentError(f"an author is a {PERSON} or an {AGENT}, not {self.kind!r}")

    def __str__(self) -> str:
        return f"{self.name} (agent)" if self.kind == AGENT else self.name


@dataclass(frozen=True)
class Reply:
    author: Author
    text: str
    at: str


@dataclass(frozen=True)
class Comment:
    id: str
    place: Lines
    quote: tuple[str, ...]  # the lines that stood there
    before: tuple[str, ...]
    after: tuple[str, ...]
    text: str
    purpose: str
    author: Author
    at: str
    project: str
    file: str
    revision: str
    fingerprint: str  # of the place's lines
    title: str = ""  # what the exhibit was about (a function's name)
    uid: str = ""
    state: str = OPEN
    replies: tuple[Reply, ...] = ()
    edited: str = ""  # when, if it was
    reason: str = ""  # why it was dropped, if a reason was given
    change: str = ""  # the proposed change it was written in, and the side its lines are on
    side: str = ""


@dataclass(frozen=True)
class Found:
    """Where a comment is in some version of its file: ``place`` (None: detached), whether that
    is another line than before, and why not if it is detached."""

    place: Lines | None
    moved: bool = False
    why: str = ""


# ---- finding the place again -----------------------------------------------------------------
def _telling(lines: Sequence[str]) -> bool:
    """Whether the text says enough to be known by itself (a lone brace does not)."""
    return len(re.findall(r"\w", "".join(lines))) >= 6


def find_again(comment: Comment, content: Sequence[str]) -> Found:
    """The comment's place in ``content``: where it was, where it went, or nowhere."""
    c = comment
    if not c.quote:
        return Found(None, why="the comment kept no text to look for")
    first, why = locate(content, c.place.first, c.quote, c.before, c.after)
    if not first:
        return Found(None, why=why)
    span = c.place.last - c.place.first
    return Found(Lines(first, first + span, c.place.text), first != c.place.first)


def locate(
    content: Sequence[str],
    old: int,
    quote: Sequence[str],
    before: Sequence[str] = (),
    after: Sequence[str] = (),
) -> tuple[int, str]:
    """The line where ``quote``, which began on line ``old``, begins in ``content`` (0 when that
    is not certain), and why not."""
    lines = [line.rstrip() for line in content]
    want, up, down = ([line.rstrip() for line in part] for part in (quote, before, after))
    size = len(want)
    hits = [
        i + 1
        for i in range(len(lines) - size + 1)
        if lines[i] == want[0] and lines[i : i + size] == want
    ]

    def around(first: int) -> bool:
        above = lines[max(first - 1 - len(up), 0) : first - 1]
        return above == up and lines[first - 1 + size : first - 1 + size + len(down)] == down

    if not hits:
        return 0, "its text is no longer in the file"
    sure = [h for h in hits if around(h)]
    if old in sure:
        return old, ""
    if len(sure) == 1:
        return sure[0], ""
    if len(sure) > 1:
        return 0, f"its text, with the same lines around it, is at {_list(sure)}"
    if len(hits) > 1:
        return 0, f"the lines around it changed, and its text is now at {_list(hits)}"
    if not _telling(want):
        return 0, "the lines around it changed, and its text says too little alone"
    if abs(hits[0] - old) > NEAR:
        return 0, f"the only place with its text, line {hits[0]}, is far from line {old}"
    return hits[0], ""


def _list(numbers: Sequence[int]) -> str:
    shown = ", ".join(map(str, numbers[:4]))
    return f"lines {shown}" + (f" and {len(numbers) - 4} more" if len(numbers) > 4 else "")


# ---- the store -------------------------------------------------------------------------------
def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _words(text: str, what: str = "the text") -> str:
    text = str(text).strip()
    if not text:
        raise CommentError(f"{what} is empty")
    if len(text) > MAX_TEXT:
        raise CommentError(f"{what} has {len(text)} characters, at most {MAX_TEXT}")
    return text


@dataclass
class CommentStore:
    """The comments under ``root``. Files are read when asked, so two windows see each other's."""

    root: Path
    now: Callable[[], str] = field(default=_now, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser()

    def path(self, project: str, file: str) -> Path:
        key = hashlib.sha256(f"{project}\n{file}".encode()).hexdigest()[:10]
        folder = re.sub(r"[^A-Za-z0-9_-]+", "-", project).strip("-") or "no-project"
        name = re.sub(r"[^A-Za-z0-9_.-]+", "-", Path(file).name).strip(".-") or "file"
        return self.root / folder / f"{name}-{key}.jsonl"

    # ---- reading ---------------------------------------------------------------------------
    def of(self, project: str, file: str) -> list[Comment]:
        """Every comment on a file, oldest first, as its events left it."""
        return list(self._read(self.path(project, file)).values())

    def everything(self) -> list[Comment]:
        found: list[Comment] = []
        for path in sorted(self.root.glob("*/*.jsonl")):
            found += self._read(path).values()
        return sorted(found, key=lambda c: c.at)

    def get(self, ident: str, origin: Origin | None = None) -> Comment:
        """One comment; with ``origin``, only that file's are looked through."""
        some = self.everything() if origin is None else self.of(origin.project, origin.file)
        for c in some:
            if c.id == ident:
                return c
        raise CommentError(f"there is no comment {ident!r}")

    def _read(self, path: Path) -> dict[str, Comment]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return {}
        found: dict[str, Comment] = {}
        for line in text.split("\n"):
            try:
                event = json.loads(line) if line.strip() else None
                if isinstance(event, dict):
                    _apply(found, event)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue  # a line cut off or of a later version: the others still count
        return found

    # ---- writing ---------------------------------------------------------------------------
    def add(
        self,
        exhibit: Exhibit,
        place: Lines,
        text: str,
        author: Author,
        purpose: str = PURPOSES[0],
        change: str = "",
        side: str = "",
    ) -> Comment:
        if purpose not in PURPOSES:
            raise CommentError(f"a comment is for one of {', '.join(PURPOSES)}, not {purpose!r}")
        try:
            place = exhibit.check(place)
        except PlaceError as exc:
            raise CommentError(str(exc)) from None
        if place.last - place.first >= MAX_QUOTE:
            raise CommentError(f"a comment is about at most {MAX_QUOTE} lines")
        o, content = exhibit.origin, exhibit.content
        made = Comment(
            id=secrets.token_hex(4),
            place=place,
            quote=tuple(content[place.first - 1 : place.last]),
            before=tuple(content[max(place.first - 1 - CONTEXT, 0) : place.first - 1]),
            after=tuple(content[place.last : place.last + CONTEXT]),
            text=_words(text),
            purpose=purpose,
            author=author,
            at=self.now(),
            project=o.project,
            file=o.file,
            revision=o.revision,
            fingerprint=fingerprint(content, place.first, place.last),
            title=o.title,
            uid=o.uid,
            change=change,
            side=side,
        )
        self._write(
            made,
            {
                "event": "added",
                "place": str(place),
                "quote": made.quote,
                "before": made.before,
                "after": made.after,
                "text": made.text,
                "purpose": purpose,
                "project": o.project,
                "file": o.file,
                "revision": o.revision,
                "fingerprint": made.fingerprint,
                "title": o.title,
                "uid": o.uid,
            }
            | ({"change": change, "side": side} if change else {}),
            author,
        )
        return made

    def answer(self, ident: str, text: str, author: Author, origin: Origin | None = None):
        """A reply. The answer of someone else than the one who wrote it makes an open comment
        answered; its writer's own reply to an answer opens it again."""
        c = self.get(ident, origin)
        if c.state not in LIVE:
            raise CommentError(f"comment {ident} is {c.state}: only the person opens it again")
        self._write(c, {"event": "answered", "text": _words(text)}, author)
        return self.get(ident, origin)

    def edit(self, ident: str, text: str, author: Author, origin: Origin | None = None):
        c = self._persons(ident, author, origin)
        if c.author.kind == AGENT:
            raise CommentError("an agent's comment stays as it was written: answer or drop it")
        self._write(c, {"event": "edited", "text": _words(text)}, author)
        return self.get(ident, origin)

    def set_state(
        self,
        ident: str,
        state: str,
        author: Author,
        reason: str = "",
        origin: Origin | None = None,
    ):
        """Resolve, drop, or open again: the person's."""
        c = self._persons(ident, author, origin)
        if state not in STATES:
            raise CommentError(f"a state is one of {', '.join(STATES)}, not {state!r}")
        self._write(c, {"event": "state", "state": state, "reason": reason.strip()}, author)
        return self.get(ident, origin)

    def _persons(self, ident: str, author: Author, origin: Origin | None) -> Comment:
        if author.kind != PERSON:
            raise CommentError("only the person edits, resolves or drops a comment: answer it")
        return self.get(ident, origin)

    def _write(self, comment: Comment, event: Mapping[str, Any], author: Author) -> None:
        path = self.path(comment.project, comment.file)
        for folder in (self.root, path.parent):
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        head = {"id": comment.id, "at": self.now(), "by": author.name, "kind": author.kind}
        line = json.dumps(head | dict(event), ensure_ascii=False) + "\n"
        flags = os.O_RDWR | os.O_CREAT | os.O_APPEND
        with os.fdopen(os.open(path, flags, 0o600), "r+b", buffering=0) as f:
            size = os.fstat(f.fileno()).st_size
            if size and os.pread(f.fileno(), 1, size - 1) != b"\n":
                line = "\n" + line  # the last write was cut off: do not join its line
            f.write(line.encode("utf-8", errors="replace"))


def _apply(found: dict[str, Comment], event: Mapping[str, Any]) -> None:
    author, at = Author(str(event["by"]), str(event["kind"])), str(event["at"])
    what, ident = event["event"], str(event["id"])
    if what == "added":
        found[ident] = Comment(
            id=ident,
            place=parse_place(event["place"]),
            quote=tuple(event["quote"]),
            before=tuple(event.get("before", ())),
            after=tuple(event.get("after", ())),
            text=str(event["text"]),
            purpose=str(event["purpose"]),
            author=author,
            at=at,
            project=str(event.get("project", "")),
            file=str(event["file"]),
            revision=str(event.get("revision", "")),
            fingerprint=str(event.get("fingerprint", "")),
            title=str(event.get("title", "")),
            uid=str(event.get("uid", "")),
            change=str(event.get("change", "")),
            side=str(event.get("side", "")),
        )
        return
    c = found[ident]
    if what == "answered":
        state = OPEN if author == c.author else ANSWERED
        found[ident] = replace(
            c, replies=(*c.replies, Reply(author, str(event["text"]), at)), state=state
        )
    elif what == "edited" and author.kind == PERSON and c.author.kind == PERSON:
        found[ident] = replace(c, text=str(event["text"]), edited=at)
    elif what == "state" and author.kind == PERSON and event["state"] in STATES:
        found[ident] = replace(c, state=event["state"], reason=str(event.get("reason", "")))
