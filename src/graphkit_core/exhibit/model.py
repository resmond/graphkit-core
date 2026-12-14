"""An exhibit: something shown so that a person and an agent can look at it, point at it and
comment on it, while the thing itself is never changed (decision D41).

``Exhibit`` is data: what it shows (``content``), what kind it is, where that came from
(``Origin``), which part is shown now, which places are shaded and why. A host draws it
(qt-graphkit's ``EvidenceWindow``) from the page ``page.code_page`` makes. The only kind built so
far is ``code``: the content is a text file's lines, of which a part is shown, never the whole of
a long file at once.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from graphkit_core.exhibit.places import Lines, check_place, line, parse_place

CODE = "code"
EVIDENCE, DOUBT, FOCUS = "evidence", "doubt", "focus"
ROLES = (EVIDENCE, DOUBT, FOCUS)  # what a shaded place is for: a role, never a colour
AROUND = 6  # lines shown before and after the function
STEP = 40  # lines one "show more" adds
MAX_SHOWN = 400  # lines shown at once: past this, the other end goes


class ExhibitError(ValueError):
    """What cannot be shown or done with an exhibit, in words for a person or an agent."""


@dataclass(frozen=True)
class Origin:
    """Where an exhibit's content came from. ``first`` to ``last`` are the lines it is about (a
    function's), which the fingerprint covers; ``uid`` is the graph's name for that thing."""

    file: str
    first: int
    last: int
    title: str = ""
    project: str = ""
    revision: str = ""  # empty: the working copy
    uid: str = ""

    @property
    def lines(self) -> Lines:
        return Lines(self.first, self.last)


@dataclass(frozen=True)
class Shade:
    place: Lines
    role: str
    why: str = ""
    by: str = ""  # "agent" for one an agent gave; empty: it came with the exhibit

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise ExhibitError(f"a shade's role is one of {', '.join(ROLES)}, not {self.role!r}")


def fingerprint(content: Sequence[str], first: int, last: int) -> str:
    """A hash of lines ``first`` to ``last``, the same as a review record's ``snippet_sha``."""
    return hashlib.sha256("\n".join(content[first - 1 : last]).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Exhibit:
    origin: Origin
    content: Sequence[str] = field(repr=False)  # the whole file's lines
    shown: Lines = line(1)  # the part on the page
    shades: tuple[Shade, ...] = ()
    kind: str = CODE
    number: int = 0  # given by the desk: how people and agents name it

    @property
    def title(self) -> str:
        return self.origin.title or self.origin.file

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.content, self.origin.first, self.origin.last)

    def code(self, place: Lines) -> str:
        """The text of some lines, as in the file: no numbers, no notes."""
        return "\n".join(self.content[place.first - 1 : place.last])

    def check(self, place: Lines) -> Lines:
        return check_place(self.content, place)

    # a kind of exhibit has its own way to write a place: these three are all that need it
    def parse(self, text: str) -> Lines:
        """A place in this exhibit from its text (PlaceError: why not)."""
        return self.check(parse_place(text))

    def write(self, place: Lines) -> str:
        return str(place)

    def words(self, place: Lines) -> str:
        return place.words

    def find(self, text: str) -> list[tuple[int, int, int]]:
        """Every time ``text`` is in the file, in either case: (line, first column, end)."""
        if not text:
            return []
        wanted = re.compile(re.escape(text), re.IGNORECASE)
        return [
            (n, m.start(), m.end())
            for n, line in enumerate(self.content, 1)
            for m in wanted.finditer(line)
        ]

    # ---- which part is shown -------------------------------------------------------------
    @property
    def above(self) -> int:
        """How many lines of the file are not shown above."""
        return self.shown.first - 1

    @property
    def below(self) -> int:
        return len(self.content) - self.shown.last

    def more_above(self, n: int = STEP) -> Exhibit:
        first = max(self.shown.first - n, 1)
        return replace(self, shown=Lines(first, min(self.shown.last, first + MAX_SHOWN - 1)))

    def more_below(self, n: int = STEP) -> Exhibit:
        last = min(self.shown.last + n, len(self.content))
        return replace(self, shown=Lines(max(self.shown.first, last - MAX_SHOWN + 1), last))

    def including(self, place: Lines) -> Exhibit:
        """The same, with the start of ``place`` on the page: the part shown grows to it, or
        moves there when it is too far away to show both."""
        if place.first in self.shown and min(place.last, place.first + STEP) in self.shown:
            return self
        wanted = _window(len(self.content), place.first, place.last, AROUND)
        first, last = (
            min(wanted.first, self.shown.first),
            max(wanted.last, self.shown.last),
        )
        near = last - first < MAX_SHOWN
        return replace(self, shown=Lines(first, last) if near else wanted)

    def shaded(self, shades: Sequence[Shade]) -> Exhibit:
        """The same, with these shades instead (PlaceError for one that is not in it)."""
        return replace(self, shades=tuple(replace(s, place=self.check(s.place)) for s in shades))


def _window(total: int, first: int, last: int, around: int) -> Lines:
    start = max(first - around, 1)
    return Lines(start, max(min(last + around, total, start + MAX_SHOWN - 1), start))


def code_exhibit(
    content: Sequence[str], origin: Origin, shades: Sequence[Shade] = (), around: int = AROUND
) -> Exhibit:
    """A part of a text file: the origin's lines with ``around`` lines before and after, at most
    ``MAX_SHOWN`` at first."""
    if not content:
        raise ExhibitError(f"{origin.file} is empty")
    if origin.first > len(content):
        raise ExhibitError(
            f"{origin.file} has {len(content)} lines, so there is no line {origin.first}"
        )
    origin = replace(origin, last=min(origin.last, len(content)))
    shown = _window(len(content), origin.first, origin.last, around)
    made = Exhibit(origin, content, shown).shaded(shades)
    return made.including(shades[0].place) if shades else made
