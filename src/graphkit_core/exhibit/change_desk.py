"""The desk for a proposed change (D45): one at a time, with its comments, and the names of its
places for the guided display: ``change:src/a.h;new=49``.

A comment is written in the file it is about, on its side of the change, in the same store as the
comments on code. So the code window shows it too, and when the change gets a new version its place
is found again in the new file, or it says that it is detached.
"""

from __future__ import annotations

from dataclasses import replace

from graphkit_core.exhibit.change import (
    NEW,
    OLD,
    ChangeExhibit,
    ChangePlace,
    Mark,
    parse_change_place,
)
from graphkit_core.exhibit.comments import LIVE, Author, Comment, CommentError, Found, find_again
from graphkit_core.exhibit.desk import Desk, Placed, _note
from graphkit_core.exhibit.model import Exhibit, ExhibitError, Origin, code_exhibit
from graphkit_core.exhibit.page import Note
from graphkit_core.exhibit.places import Lines, PlaceError
from graphkit_core.node_text import commit_of

CHANGE_PREFIX = "change:"


class ChangeDesk(Desk):
    prefix = CHANGE_PREFIX

    # ---- what is open ----------------------------------------------------------------------
    def get(self, number: int = 0) -> ChangeExhibit:
        found = self.exhibits.get(number or self.current)
        if found is None:
            raise ExhibitError("no proposed change is open")
        return found

    def show(self, exhibit: ChangeExhibit, place: Lines | None = None) -> ChangeExhibit:
        """The same change again keeps what was folded, viewed and opened in it."""
        was = self.exhibits.get(1)
        if was is not None and (was.name, was.change) == (exhibit.name, exhibit.change):
            exhibit = was.marked(exhibit.marks)
        self.exhibits[1] = replace(exhibit, number=1)
        for p in self.placed(1):  # what is commented on is on the page, unless its file is folded
            at = p.found.place
            if at is not None and p.comment.state in LIVE:
                exhibit = exhibit.with_rows(at.first, at.last)
        self._numbers.clear()  # one change at a time: it is always number 1
        return super().show(exhibit, place)

    def mark(self, marks: list[Mark]) -> None:
        if self.exhibits:
            self.update(self.get().marked(marks))

    # ---- names of places ---------------------------------------------------------------------
    def name(self, number: int, place: Lines) -> str:
        return f"{self.prefix}{self.get(number).write(place)}"

    def resolve(self, name: str) -> tuple[ChangeExhibit, Lines]:
        if not name.startswith(self.prefix):
            raise PlaceError(f"{name!r} is not a place in a change")
        ex = self.get()
        return ex, ex.parse(name[len(self.prefix) :])

    @staticmethod
    def title(exhibit: ChangeExhibit, place: Lines) -> str:
        at = exhibit.change.place_of(place)
        file = at.path.rpartition("/")[2]
        return f"{at.words} of {file}" if at.side else f"the file {file}"

    # ---- comments ------------------------------------------------------------------------------
    def code(self, number: int, place: Lines) -> tuple[Exhibit, Lines, ChangePlace]:
        """The file a place is in, as code, with the place's lines there (ExhibitError: it has
        none)."""
        ex = self.get(number)
        at = ex.change.place_of(place)
        f = ex.change.files[ex.change.file(at.path)]
        lines = f.lines(at.side or NEW)
        if not at.side or lines is None:
            raise ExhibitError("pick lines of the file: click a line's number")
        revision = commit_of(ex.change.base if at.side == OLD else ex.change.head)
        origin = Origin(
            f.name(at.side), at.first, at.last, ex.title, ex.origin.project, revision[:12]
        )
        return code_exhibit(lines, origin), Lines(at.first, at.last, at.text), at

    def comment(
        self, number: int, place: Lines, text: str, author: Author, purpose: str = "comment"
    ) -> Comment:
        try:
            code, lines, at = self.code(number, place)
        except ExhibitError as exc:
            raise CommentError(str(exc)) from None
        name = self.get(number).name
        made = self._store().add(code, lines, text, author, purpose, name, at.side)
        self._told(number)
        return made

    def placed(self, number: int = 0) -> list[Placed]:
        """Every comment written in this change, with its rows in the version shown."""
        ex = self.get(number)
        if self.comments is None:
            return []
        out = []
        for c in self.comments.everything():
            if c.change != ex.name or c.project != ex.origin.project:
                continue
            i = self._file(ex, c)
            lines = ex.change.files[i].lines(c.side) if i is not None else None
            if lines is None:
                gone = Found(None, why="its file is not in this change any more")
                out.append(Placed(c, gone))
                continue
            found = find_again(c, lines)
            if found.place is not None:
                ends = [ex.change.row(i, c.side, n) for n in (found.place.first, found.place.last)]
                if not all(ends):
                    found = Found(None, why="its lines are not on the page")
                else:
                    found = Found(Lines(*ends, found.place.text), found.moved)
            out.append(Placed(c, found))
        return out

    @staticmethod
    def _file(ex: ChangeExhibit, c: Comment) -> int | None:
        return next((i for i, f in enumerate(ex.change.files) if f.name(c.side) == c.file), None)

    def notes(self, number: int, every: bool = False) -> tuple[list[Note], str]:
        ex = self.get(number)
        notes, over = [], 0
        for p in self.placed(number):
            c = p.comment
            if c.state not in LIVE and not every:
                over += 1
                continue
            side = c.side if c.side in (OLD, NEW) else NEW
            was = ChangePlace(c.file, side, c.place.first, c.place.last, c.place.text).words
            row = p.found.place.last if p.found.place is not None else 0
            if not row:  # under its file's own row, or the first one's
                row = ex.change.files[self._file(ex, c) or 0].row
            notes.append(_note(p, row, was))
        return notes, f"{over} resolved or dropped" if over else ""


def places_of(marks: list[tuple[str, str, str]], exhibit: ChangeExhibit) -> list[Mark]:
    """Marks from (role, word, place); a place that is not in the change is left out."""
    out = []
    for role, word, place in marks:
        try:
            rows = exhibit.change.side_rows(parse_change_place(place))
        except PlaceError:
            continue
        out.append(Mark(tuple(rows), role, word))
    return out


__all__ = ["CHANGE_PREFIX", "ChangeDesk", "places_of"]
