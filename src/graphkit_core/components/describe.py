"""What a component declares about itself, for the engine that arranges components.

One description for a card and for a panel (they are one kind): its role; whether one works in
it and whether it wants room; the levels of showing it can take and the one it starts at; the
ways it can stand and where; its least and wished size and where its bands end; what it opens on
and after how long it goes back; whether what is asked for in it lets go when the work moves on;
what it says more about and what it holds; the verbs it takes and the events it tells of. One
that floats over the work also says what it does while it is in the way; one that opens on the
pointer may say that the pointer has to rest on it first, and on which of its parts that does
not count.

In a file it is the block ``describes`` of an MWidget spec (``mwidget.spec``)::

    describes:
      role: region
      holds_work: true
      wants_room: false
      shows: [strip, open]          # lowest first
      starts: strip
      stands: [docked, floating]    # the way it stands at the start comes first
      at: right
      size: {least: [18, 3], wished: [32, 12]}   # characters wide by lines high
      bands: {amount: {none: 0, few: 4, many: 12}}
      opens_on: [key, press, script]
      opens_after_resting: 0.35     # seconds the pointer rests on it first; absent: as it comes
      not_resting_on: [buttons]     # its own parts on which a resting pointer does not open it
      goes_back_after: 1.5          # seconds; absent: it stays
      in_the_way: lets what is behind show through   # of one that floats; absent: it says nothing
      lets_go: when the work moves on             # absent: until asked again
      details: [graph]              # the components whose current thing it says more about
      owns: [plan/page]             # the components it holds
      takes: [show, place, size]
      tells: [opened, closed]

Sizes are in characters and lines, so they follow the text size; a host turns them into pixels
from its font (``Description.pixels``). No word here is read from a widget: a term exists only
when another component's behaviour depends on it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Any

from graphkit_core.components import words as W

Size = tuple[int, int]  # characters wide, lines high; 0: not said
NOT_SAID: Size = (0, 0)


class DescribeError(ValueError):
    """A description that cannot be read; its text starts with the word that is wrong."""


@dataclass(frozen=True)
class Description:
    role: str = "region"
    holds_work: bool = False  # the person works in it; one that does not is only read or used
    wants_room: bool = False  # worked in, it takes the room the others can spare
    shows: tuple[str, ...] = (W.OPEN,)  # the levels of showing it can take, lowest first
    starts: str = ""  # the level it begins at; "": it is left as it is
    stands: tuple[str, ...] = ()  # docked, floating, own window
    at: str = ""  # a side or a named spot; two at one place do not both stay open
    least: Size = NOT_SAID  # the smallest it works at
    wished: Size = NOT_SAID  # what it would like
    bands: Mapping[str, Mapping[str, float]] = field(default_factory=dict, hash=False)
    opens_on: tuple[str, ...] = ()
    # seconds the pointer has to rest on it before that opens it; None: it opens as it comes
    opens_after_resting: float | None = None
    not_resting_on: tuple[str, ...] = ()  # its own parts where a resting pointer does not open it
    goes_back_after: float | None = None  # seconds after it was left; None: it stays
    # floating over the work, what it does while it covers something one may want to see
    in_the_way: str = ""
    lets_go: bool = False  # what is asked for in it lets go when the work moves on
    details: tuple[str, ...] = ()  # the components whose current thing it says more about
    owns: tuple[str, ...] = ()  # the components it holds
    takes: tuple[str, ...] = ()  # the verbs it takes
    tells: tuple[str, ...] = ()  # the events it tells of

    def __post_init__(self) -> None:
        if self.role not in W.ROLES:
            raise DescribeError(f"role: {self.role!r} is not one of {', '.join(W.ROLES)}")
        _among("shows", self.shows, W.LEVELS)
        if not self.shows or list(self.shows) != sorted(set(self.shows), key=W.LEVELS.index):
            raise DescribeError(f"shows: {list(self.shows)} names its levels once, lowest first")
        if self.starts and self.starts not in self.shows:
            raise DescribeError(f"starts: {self.starts!r} is not a level it shows")
        _among("stands", self.stands, W.STANDS)
        _among("opens_on", self.opens_on, W.OPENS_ON)
        _among("takes", self.takes, W.VERBS)
        _among("tells", self.tells, W.EVENTS)
        for name, size in (("least", self.least), ("wished", self.wished)):
            if len(size) != 2 or any(not isinstance(n, int) or n < 0 for n in size):
                raise DescribeError(f"size: {name}: two whole numbers, characters by lines")
        if any(w and w < n for n, w in zip(self.least, self.wished, strict=True)):
            raise DescribeError("size: wished is smaller than least")
        if self.goes_back_after is not None and self.goes_back_after < 0:
            raise DescribeError("goes_back_after: seconds, not less than none")
        if self.opens_after_resting is not None:
            if self.opens_after_resting < 0:
                raise DescribeError("opens_after_resting: seconds, not less than none")
            if W.ON_POINTER not in self.opens_on:
                raise DescribeError("opens_after_resting: only what opens on the pointer rests")
        _among("not_resting_on", self.not_resting_on, W.OWN_PARTS)
        if self.not_resting_on and self.opens_after_resting is None:
            raise DescribeError("not_resting_on: goes with opens_after_resting")
        if self.in_the_way:
            if self.in_the_way not in W.IN_THE_WAY:
                raise DescribeError(
                    f"in_the_way: {self.in_the_way!r} is not one of {', '.join(W.IN_THE_WAY)}"
                )
            if W.FLOATING not in self.stands:
                raise DescribeError("in_the_way: only what floats can be in the way")
        for term, edges in self.bands.items():
            if term == W.ROOM:
                raise DescribeError("bands: room follows from the least and the wished size")
            if term not in W.BANDS:
                raise DescribeError(f"bands: {term!r} is not one of {', '.join(W.BANDS)}")
            names = list(edges)
            _among(f"bands: {term}", names, W.BANDS[term][:-1])  # the last has no end
            ends = [edges[n] for n in sorted(names, key=W.BANDS[term].index)]
            if ends != sorted(ends):
                raise DescribeError(f"bands: {term}: each band ends above the one before")

    # ---- the levels it can take
    @property
    def lowest(self) -> str:
        return self.shows[0]

    @property
    def standing_low(self) -> str:
        """The least it can show and still be there: its strip if it has one."""
        return next((x for x in self.shows if W.above(x, W.AWAY)), self.shows[0])

    @property
    def closed(self) -> str:
        """Where it goes when it is closed: the least it can show and still be there, if that
        is less than open; else its lowest level."""
        return self.standing_low if W.above(W.OPEN, self.standing_low) else self.lowest

    def nearest(self, level: str) -> str:
        """The level it can take that comes nearest to the one asked."""
        if level in self.shows:
            return level
        at = W.LEVELS.index(level)
        return min(self.shows, key=lambda x: abs(W.LEVELS.index(x) - at))

    # ---- its bands
    def room(self, have: Size) -> str:
        """The room it has against its least and wished size: none, tight, enough or spare. A
        dimension that is not said asks for nothing."""
        if any(h < n for h, n in zip(have, self.least, strict=True)):
            return W.NONE
        wished = [w or n for n, w in zip(self.least, self.wished, strict=True)]
        if any(h < w for h, w in zip(have, wished, strict=True)):
            return W.TIGHT
        over = [h > w for h, w in zip(have, wished, strict=True) if w]
        return W.SPARE if over and all(over) else W.ENOUGH

    def band(self, term: str, number: float) -> str:
        """The band of ``term`` that ``number`` falls in, by where this component's bands end
        (each end is the highest number that is still that band; the last band has no end)."""
        names = W.BANDS[term]
        edges = self.bands.get(term) or {}
        if not edges:
            raise DescribeError(f"bands: nothing says where {term} ends")
        for name in names[:-1]:
            if name in edges and number <= edges[name]:
                return name
        return names[-1]

    def pixels(self, cell: tuple[float, float]) -> tuple[Size, Size]:
        """Its least and wished size in pixels, for a host whose character is ``cell`` (width,
        line height) pixels."""
        least, wished = (
            (round(size[0] * cell[0]), round(size[1] * cell[1]))
            for size in (self.least, self.wished)
        )
        return least, wished


def _among(word: str, given, known) -> None:
    unknown = [x for x in given if x not in known]
    if unknown:
        raise DescribeError(f"{word}: {unknown} is not among {', '.join(map(str, known))}")


WORDS = tuple(f.name for f in fields(Description) if f.name not in ("least", "wished")) + ("size",)


def _names(word: str, raw: Any) -> tuple[str, ...]:
    if isinstance(raw, str) or not isinstance(raw, list | tuple):
        raise DescribeError(f"{word}: a list of words")
    return tuple(str(x) for x in raw)


def _yes(word: str, raw: Any) -> bool:
    if not isinstance(raw, bool):
        raise DescribeError(f"{word}: true or false")
    return raw


def _size(raw: Any) -> dict[str, Size]:
    if not isinstance(raw, dict) or set(raw) - {"least", "wished"}:
        raise DescribeError("size: least and wished, each [characters, lines]")
    out = {}
    for name, pair in raw.items():
        if not isinstance(pair, list | tuple) or len(pair) != 2:
            raise DescribeError(f"size: {name}: [characters, lines]")
        if any(isinstance(n, bool) or not isinstance(n, int) for n in pair):
            raise DescribeError(f"size: {name}: two whole numbers, characters by lines")
        out[name] = (pair[0], pair[1])
    return out


def _bands(raw: Any) -> dict[str, dict[str, float]]:
    if not isinstance(raw, dict) or not all(isinstance(v, dict) for v in raw.values()):
        raise DescribeError("bands: for each term, where its bands end")
    try:
        return {str(t): {str(k): float(v) for k, v in e.items()} for t, e in raw.items()}
    except (TypeError, ValueError):
        raise DescribeError("bands: each band ends at a number") from None


def read(raw: Any, implied: Description | None = None) -> Description:
    """The description a ``describes`` block gives, over what is ``implied`` for the component
    (what holds without a block). Raises ``DescribeError``, which starts with the word at fault."""
    base = implied or Description()
    if raw is None:
        return base
    if not isinstance(raw, dict):
        raise DescribeError("describes: a block of words, each with its value")
    unknown = sorted(str(k) for k in set(raw) - set(WORDS))
    if unknown:
        raise DescribeError(f"{unknown[0]}: not a word of a description ({', '.join(WORDS)})")
    given: dict[str, Any] = {}
    for word, value in raw.items():
        if word in ("holds_work", "wants_room"):
            given[word] = _yes(word, value)
        elif word in (
            "shows",
            "stands",
            "opens_on",
            "not_resting_on",
            "details",
            "owns",
            "takes",
            "tells",
        ):
            given[word] = _names(word, value)
        elif word == "size":
            given.update(_size(value))
        elif word == "bands":
            given[word] = _bands(value)
        elif word in ("goes_back_after", "opens_after_resting"):
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise DescribeError(f"{word}: seconds")
            given[word] = float(value)
        elif word == "lets_go":
            if value != W.LETS_GO:
                raise DescribeError(f"lets_go: {W.LETS_GO!r}, or leave it out")
            given[word] = True
        else:  # role, starts, at, in_the_way
            if not isinstance(value, str):
                raise DescribeError(f"{word}: a word")
            given[word] = value
    if "shows" in given and "starts" not in given and base.starts not in given["shows"]:
        given["starts"] = ""  # the implied start is not a level it shows any more
    return replace(base, **given)
