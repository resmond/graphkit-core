"""The desk: the exhibits that are open, their numbers, what is shaded on them and the comments on
them. A host's windows draw it (``Windows``; qt-graphkit's ``EvidenceWindows``), and the agent's
tools (``exhibit.tools``) work on it.

An exhibit keeps its number while the app runs, also when it is closed and shown again, so "2" in
a conversation never changes its meaning. A place in one has a name the guided display can point
at: ``code:lines=1758`` in the one shown last, ``code:2:lines=1758`` in number 2.

Where the person is looking (``Look``) is asked for at the moment someone wants to know; the desk
keeps none of it, and there is no log. Where they rest the mouse is told only while they have
turned that on.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol

from graphkit_core.exhibit.comments import (
    AGENT,
    LIVE,
    OPEN,
    PERSON,
    Author,
    Comment,
    CommentError,
    CommentStore,
    Found,
    find_again,
)
from graphkit_core.exhibit.model import Exhibit, ExhibitError, Shade
from graphkit_core.exhibit.page import Note
from graphkit_core.exhibit.places import Lines, PlaceError, parse_place
from graphkit_core.node_text import commit_of

PREFIX = "code:"
NAMES = {
    "comment": "Comment",
    "question": "Question",
    "change": "Change wanted",
    "doubt": "Doubt",
    "praise": "Praise",
}


@dataclass(frozen=True)
class Look:
    """What the person has in front of them, as of now."""

    in_view: Lines | None = None
    clicked: Lines | None = None
    selected: Lines | None = None
    resting: Lines | None = None  # only while ``shares`` is on
    shares: bool = False  # the person lets an agent know where their mouse rests
    moved_by: str = ""  # who moved the view last: "person" or "agent"


class Windows(Protocol):
    """What the desk needs of a host. Every call is made on the thread that draws."""

    def show(self, exhibit: Exhibit, place: Lines | None) -> None: ...
    def changed(self, number: int) -> None: ...  # its part shown, shades or comments
    def look(self, number: int) -> Look: ...
    def close(self, number: int) -> None: ...


@dataclass(frozen=True)
class Placed:
    """A comment and where it is in the version on the desk."""

    comment: Comment
    found: Found


class Desk:
    prefix = PREFIX  # of its places' names

    def __init__(
        self,
        comments: CommentStore | None = None,
        open_node: Callable[[str], Exhibit] | None = None,
        standing: Callable[[Exhibit], str] = lambda exhibit: "",
    ) -> None:
        """``open_node(name)``: the exhibit for something in the graph, or ExhibitError."""
        self.windows: Windows | None = None
        self.comments = comments
        self.open_node = open_node
        self.standing = standing
        self.exhibits: dict[int, Exhibit] = {}  # open now
        self.current = 0  # the one shown last
        self._numbers: dict[tuple, int] = {}

    # ---- what is open ----------------------------------------------------------------------
    def get(self, number: int = 0) -> Exhibit:
        """An open exhibit; 0: the one shown last."""
        found = self.exhibits.get(number or self.current)
        if found is None:
            if number:
                raise ExhibitError(f"exhibit {number} is not open")
            raise ExhibitError("no exhibit is open: exhibit_show opens one")
        return found

    def show(self, exhibit: Exhibit, place: Lines | None = None) -> Exhibit:
        """Put it in front of the person, at ``place``."""
        o = exhibit.origin
        key = (o.project, o.file, o.revision, o.first, o.last)
        number = self._numbers.setdefault(key, len(self._numbers) + 1)
        if place is not None:
            place = exhibit.check(place)
            exhibit = exhibit.including(place)
        exhibit = replace(exhibit, number=number)
        self.exhibits[number], self.current = exhibit, number
        if self.windows is not None:
            self.windows.show(exhibit, place)
        return exhibit

    def closed(self, number: int) -> None:
        """A window let go of it (closed, or it shows another one now)."""
        self.exhibits.pop(number, None)
        if number == self.current:
            self.current = max(self.exhibits, default=0)

    def close(self, number: int = 0) -> int:
        n = self.get(number).number
        if self.windows is not None:
            self.windows.close(n)
        self.closed(n)
        return n

    def update(self, exhibit: Exhibit) -> Exhibit:
        self.exhibits[exhibit.number] = exhibit
        if self.windows is not None:
            self.windows.changed(exhibit.number)
        return exhibit

    def look(self, number: int = 0) -> Look:
        n = self.get(number).number
        return self.windows.look(n) if self.windows is not None else Look()

    def shade(self, number: int, place: Lines, role: str, why: str = "") -> Exhibit:
        """An agent's shade: beside those that came with the exhibit."""
        ex = self.get(number)
        kept = [s for s in ex.shades if not (s.by == AGENT and s.place == place)]
        return self.update(ex.shaded([*kept, Shade(place, role, why, AGENT)]))

    def unshade(self, number: int) -> Exhibit:
        """Take away what an agent shaded."""
        ex = self.get(number)
        return self.update(ex.shaded([s for s in ex.shades if s.by != AGENT]))

    # ---- names of places, for the guided display ---------------------------------------------
    def name(self, number: int, place: Lines) -> str:
        return f"{self.prefix}{number}:{place}"

    def resolve(self, name: str) -> tuple[Exhibit, Lines]:
        """What ``code:lines=1758`` or ``code:2:lines=1758`` stands for now."""
        if not name.startswith(PREFIX):
            raise PlaceError(f"{name!r} is not a place in an exhibit")
        head, sep, rest = name[len(PREFIX) :].partition(":")
        number = int(head) if sep and head.isdigit() else 0
        ex = self.get(number)
        return ex, ex.check(parse_place(rest if number else name[len(PREFIX) :]))

    @staticmethod
    def title(exhibit: Exhibit, place: Lines) -> str:
        return f"{exhibit.words(place)} of {exhibit.title}"

    # ---- comments --------------------------------------------------------------------------
    def placed(self, number: int = 0) -> list[Placed]:
        """Every comment on the file, each with where it is in the version shown."""
        ex = self.get(number)
        if self.comments is None:
            return []
        found = self.comments.of(ex.origin.project, ex.origin.file)
        # one on a line that a change removed is about that change, not about this file
        return [Placed(c, find_again(c, ex.content)) for c in found if c.side != "old"]

    def comment(
        self, number: int, place: Lines, text: str, author: Author, purpose: str = "comment"
    ) -> Comment:
        made = self._store().add(self.get(number), place, text, author, purpose)
        self._told(number)
        return made

    def answer(self, ident: str, text: str, author: Author) -> Comment:
        made = self._store().answer(ident, text, author)
        self._told()
        return made

    def edit(self, ident: str, text: str, author: Author) -> Comment:
        made = self._store().edit(ident, text, author)
        self._told()
        return made

    def set_state(self, ident: str, state: str, author: Author, reason: str = "") -> Comment:
        made = self._store().set_state(ident, state, author, reason)
        self._told()
        return made

    def _store(self) -> CommentStore:
        if self.comments is None:
            raise CommentError("comments are not kept here")
        return self.comments

    def _told(self, number: int = 0) -> None:
        if self.windows is not None:
            for n in [number] if number else list(self.exhibits):
                self.windows.changed(n)

    def notes(self, number: int, every: bool = False) -> tuple[list[Note], str]:
        """The comments as notes for the page, and a line that counts what is not on it.
        ``every``: resolved and dropped ones too."""
        ex = self.get(number)
        notes, away, over = [], 0, 0
        for p in self.placed(number):
            c = p.comment
            if c.state not in LIVE and not every:
                over += 1
                continue
            if p.found.place is None:
                mine = c.uid == ex.origin.uid if c.uid else c.place.first in ex.origin.lines
                if mine:
                    notes.append(_note(p, 0))
                else:
                    away += 1
            elif p.found.place.last in ex.shown:
                notes.append(_note(p, p.found.place.last))
            else:
                away += 1
        said = []
        if away:
            said.append(f"{away} comment{'' if away == 1 else 's'} elsewhere in the file")
        if over:
            said.append(f"{over} resolved or dropped")
        return notes, ", ".join(said)


def _day(at: str) -> str:
    """The day of a stored time (UTC) where the person is."""
    try:
        return datetime.fromisoformat(at).astimezone().date().isoformat()
    except ValueError:
        return at[:10]


def _note(p: Placed, line: int, was: str = "") -> Note:
    """``was``: the place it was written on, in words (default: its lines)."""
    c = p.comment
    was = was or c.place.words
    head = f"{NAMES.get(c.purpose, c.purpose)} by {c.author}, {_day(c.at)}: {c.state}"
    if c.edited:
        head += f", edited {_day(c.edited)}"
    if c.reason:
        head += f" ({c.reason})"
    if p.found.place is None:
        head += f". DETACHED from {was}: {p.found.why}"
    elif p.found.moved:
        head += f". Moved here from {was}"
    elif c.place.first != c.place.last or c.place.text:
        head += f", on {was}"
    text = c.text
    if p.found.place is None:
        text = "It was about: " + " / ".join(q.strip() for q in c.quote[:3]) + "\n" + text
    if c.state in LIVE:
        edit = [("edit", "Edit")] if c.author.kind == PERSON else []
        acts = [("answer", "Answer"), *edit, ("resolved", "Resolve"), ("dropped", "Drop")]
    else:
        acts = [(OPEN, "Open again")]
    replies = [(f"{r.author}, {_day(r.at)}:", r.text) for r in c.replies]
    return Note(line, c.id, head, text, acts, replies)


def described(placed: Placed) -> dict[str, Any]:
    """A comment as data, for an agent."""
    c, found = placed.comment, placed.found
    out: dict[str, Any] = {
        "id": c.id,
        "state": c.state,
        "for": c.purpose,
        "by": c.author.name,
        "by_kind": c.author.kind,
        "at": c.at,
        "text": c.text,
        "about": "\n".join(c.quote),
        "file": c.file,
    }
    if c.title:
        out["title"] = c.title
    if found.place is not None:
        out["place"] = str(found.place)
        if found.moved:
            out["moved_from"] = str(c.place)
    else:
        out |= {"detached": found.why, "was_at": str(c.place)}
    if c.replies:
        out["replies"] = [
            {"by": r.author.name, "by_kind": r.author.kind, "at": r.at, "text": r.text}
            for r in c.replies
        ]
    return out


def origin_words(exhibit: Exhibit, standing: str) -> str:
    """The origin line: the file, the lines, the revision, and how the graph stands to it."""
    o = exhibit.origin
    at = f" at {commit_of(o.revision)}" if o.revision else ""
    return f"{o.file}, {o.lines.words}{at}" + (f": {standing}" if standing else "")


def shade_words(shades: Sequence[Shade]) -> list[tuple[str, list[Shade]]]:
    """The shades by role, in the order they were given: a colour always has its word."""
    by: dict[str, list[Shade]] = {}
    for s in shades:
        by.setdefault(s.role, []).append(s)
    return list(by.items())
