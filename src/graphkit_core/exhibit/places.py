"""Places in an exhibit: one short text that says where, the same for a person, an agent, a shade
and a comment (the grammar of qt-graphkit's ``docs/exhibits.md``).

For code: ``lines=1758``, ``lines=1757-1759`` (counted from 1, both ends included) and
``lines=1758;text=touchedObjs`` (a word on a line; everything after ``text=`` is the word, as it
is written). Other kinds of exhibit will add their own addresses here (a cell, a rectangle).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

_LINES = re.compile(r"^lines=([1-9][0-9]{0,8})(?:-([1-9][0-9]{0,8}))?(?:;text=(.+))?$")
FORMS = "lines=12, lines=12-15 or lines=12;text=word"


class PlaceError(ValueError):
    """A place that cannot be read, or is not in the exhibit, with what is wrong."""


@dataclass(frozen=True, order=True)
class Lines:
    """Lines ``first`` to ``last``; with ``text``, the first time it stands in them."""

    first: int
    last: int
    text: str = ""

    def __post_init__(self) -> None:
        if not 1 <= self.first <= self.last:
            raise PlaceError(f"lines {self.first}-{self.last}: count from 1, first before last")
        if "\n" in self.text:
            raise PlaceError("the text of a place is on one line")

    def __str__(self) -> str:
        span = f"{self.first}" if self.first == self.last else f"{self.first}-{self.last}"
        return f"lines={span}" + (f";text={self.text}" if self.text else "")

    @property
    def words(self) -> str:
        """For people: ``line 1758``, ``lines 1757 to 1759``."""
        if self.first == self.last:
            where = f"line {self.first}"
        else:
            where = f"lines {self.first} to {self.last}"
        return f'"{self.text}" on {where}' if self.text else where

    def __contains__(self, line: object) -> bool:
        return isinstance(line, int) and self.first <= line <= self.last


def line(n: int) -> Lines:
    return Lines(n, n)


def parse_place(text: str) -> Lines:
    """A place from its text; PlaceError says which forms there are."""
    m = _LINES.match(text.strip() if ";text=" not in text else text.lstrip())
    if m is None:
        raise PlaceError(f"{text!r} is not a place: write {FORMS}")
    first = int(m[1])
    return Lines(first, int(m[2] or first), m[3] or "")


def find_word(content: Sequence[str], place: Lines) -> tuple[int, int, int] | None:
    """(line, first column, end column) of the place's text, counted from 0 for columns; None
    when it is not in those lines. A whole word is preferred to a part of one."""
    word = place.text
    whole = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)")
    rows = range(place.first, min(place.last, len(content)) + 1)
    for n in rows:
        if (m := whole.search(content[n - 1])) is not None:
            return n, m.start(), m.end()
    for n in rows:
        if (at := content[n - 1].find(word)) >= 0:
            return n, at, at + len(word)
    return None


def check_place(content: Sequence[str], place: Lines) -> Lines:
    """``place`` if it is in ``content`` (PlaceError if not); a word's place is narrowed to the
    line it stands on."""
    if place.last > len(content):
        raise PlaceError(f"{place.words}: the file has {len(content)} lines")
    if not place.text:
        return place
    found = find_word(content, place)
    if found is None:
        raise PlaceError(f"{place.text!r} is not on {Lines(place.first, place.last).words}")
    return Lines(found[0], found[0], place.text)
