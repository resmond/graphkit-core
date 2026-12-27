"""One set of words for how much of a component shows, and the one place that maps it to and
from the words in use.

The term sheet's levels are ``words.LEVELS``: hidden, away, strip, small, open, full. Nine sets of
other words grew for the same thing; the ones a host is still told in are mapped here, each to a
level and, where it lasts only a while, the manner "for a moment" (what cards call a peek). The
old words stay as what a host is told until its own brief; no rule reads them.

- ``card``: an MWidget card's states (``mwidget.card``); no card at all is ``None``;
- ``presence``: how much of itself a panel shows (``presence``);
- ``desk``: a surface on the desk (``mwidget.desk``): not shown, held out of sight by the host,
  shrunk, or shown;
- ``room``: the forms the room maker gives (``space``);
- ``unfolding``: an unfolding card's numbered levels (``mwidget.unfolding``), 0 at rest;
- ``fold``: a section, or a level that folds to its title (``mwidget.desk``, ``fold``).

The words are spelt out here, not imported: this package knows no desk, card or presence. A
test holds them against the modules that own them.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from graphkit_core.components import words as W


@dataclass(frozen=True)
class Shown:
    """A level of showing, and whether it is taken only for a moment, then back."""

    level: str
    for_a_moment: bool = False


def _levels(**words: str) -> dict[Any, Shown]:
    return {k: Shown(v) for k, v in words.items()}


CARD, PRESENCE, DESK, ROOM, UNFOLDING, FOLD = SETS = (
    "card",
    "presence",
    "desk",
    "room",
    "unfolding",
    "fold",
)
WORDS: dict[str, dict[Any, Shown]] = {
    CARD: {
        None: Shown(W.HIDDEN),
        "label": Shown(W.STRIP),
        "peek": Shown(W.OPEN, for_a_moment=True),
        "open": Shown(W.OPEN),
        "expanded": Shown(W.FULL),
    },
    PRESENCE: {
        "hidden": Shown(W.HIDDEN),
        "resting": Shown(W.STRIP),
        "near": Shown(W.OPEN, for_a_moment=True),  # pinned, it is the card's open
        "presented": Shown(W.OPEN),  # a guide points into it: until the guide moves on
    },
    DESK: _levels(hidden=W.HIDDEN, held=W.AWAY, shrunk=W.SMALL, shown=W.OPEN),
    ROOM: _levels(
        hidden=W.HIDDEN,
        ground=W.AWAY,  # the graph off stage: behind the others, and due back
        strip=W.STRIP,
        part=W.SMALL,
        map=W.SMALL,
        full=W.OPEN,
        wide=W.FULL,
    ),
    UNFOLDING: {0: Shown(W.STRIP), 1: Shown(W.SMALL), 2: Shown(W.OPEN), 3: Shown(W.FULL)},
    FOLD: _levels(folded=W.STRIP, open=W.OPEN),
}


def level_of(words: str, word: Any) -> Shown:
    """The sheet's level for a word of one of the sets in use."""
    try:
        return WORDS[words][word]
    except KeyError:
        raise ValueError(f"{words}: no word {word!r}") from None


def word_for(
    words: str, level: str, for_a_moment: bool = False, among: Collection[Any] | None = None
) -> Any:
    """What a host that speaks ``words`` is told for a level: the word that says it, also its
    manner if one does; else the word of the nearest level, and of two as near the one on the same
    side of being in sight. ``among``: the words this component has (the forms it can take)."""
    have = {w: s for w, s in WORDS[words].items() if among is None or w in among}
    if not have:
        raise ValueError(f"{words}: none of its words is among {among!r}")
    at, seen = W.LEVELS.index(level), W.above(level, W.AWAY)

    def far(word: Any) -> tuple[int, bool, bool]:
        shown = have[word]
        steps = abs(W.LEVELS.index(shown.level) - at)
        return steps, W.above(shown.level, W.AWAY) != seen, shown.for_a_moment != for_a_moment

    return min(have, key=far)
