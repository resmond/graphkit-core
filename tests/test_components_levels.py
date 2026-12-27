"""One set of words for how much shows (D88): the map to and from the words in use, held
against the modules that own those words."""

from __future__ import annotations

import pytest

from graphkit_core import presence, space
from graphkit_core.components import words as W
from graphkit_core.components.levels import (
    CARD,
    DESK,
    FOLD,
    PRESENCE,
    ROOM,
    SETS,
    UNFOLDING,
    WORDS,
    Shown,
    level_of,
    word_for,
)
from graphkit_core.mwidget import card, desk, state, unfolding


def test_the_map_names_the_words_their_modules_use():
    assert set(WORDS) == set(SETS)
    assert (
        set(WORDS[CARD])
        == {None, *state.STATES}
        == {None, card.LABEL, card.PEEK, card.OPEN, card.EXPANDED}
    )
    assert tuple(WORDS[PRESENCE]) == presence.STATES
    assert set(desk.PLACEMENTS) - set(WORDS[DESK]) == {"docked", "floating"}  # ways to stand
    assert set(WORDS[FOLD]) == set(desk.FOLDS)
    assert set(WORDS[UNFOLDING]) == {
        0,
        unfolding.LOW_LEVEL,
        unfolding.OPEN_LEVEL,
        unfolding.NEXT_LEVEL,
    }
    review = space.review_plan(
        {"lenses": (40, 300), "code": (40, 300)},
        {"part": (1, 1), "full": (2, 2), "wish": (3, 3)},
        (5, 5),
    )
    off_stage = space.review_plan(
        {"lenses": (40, 300), "code": (40, 300)},
        {"part": (1, 1), "full": (2, 2), "wish": (3, 3)},
        (5, 5),
        graph=False,
    )
    forms = {f.name for plan in (review, off_stage) for fs in plan.panels.values() for f in fs}
    assert forms == set(WORDS[ROOM])
    assert all(s.level in W.LEVELS for words in WORDS.values() for s in words.values())


def test_each_word_in_use_has_its_level():
    assert level_of(CARD, "label") == Shown(W.STRIP) and level_of(CARD, None) == Shown(W.HIDDEN)
    assert level_of(CARD, "peek") == Shown(W.OPEN, for_a_moment=True)
    assert level_of(CARD, "expanded") == Shown(W.FULL)
    assert level_of(PRESENCE, "resting") == Shown(W.STRIP)  # small but showing
    assert level_of(PRESENCE, "near") == level_of(CARD, "peek")
    assert level_of(DESK, "held") == Shown(W.AWAY) and level_of(DESK, "shrunk") == Shown(W.SMALL)
    assert level_of(ROOM, "part") == Shown(W.SMALL) and level_of(ROOM, "wide") == Shown(W.FULL)
    assert level_of(UNFOLDING, 1) == Shown(W.SMALL) and level_of(UNFOLDING, 3) == Shown(W.FULL)
    assert level_of(FOLD, "folded") == Shown(W.STRIP)
    with pytest.raises(ValueError, match="desk: no word 'resting'"):
        level_of(DESK, "resting")


def test_a_level_goes_back_to_the_word_a_host_is_told():
    for words in SETS:
        for word, shown in WORDS[words].items():
            back = word_for(words, shown.level, shown.for_a_moment)
            assert WORDS[words][back] == shown, (words, word)  # the same level, in its words
    assert word_for(CARD, W.OPEN) == "open" and word_for(CARD, W.OPEN, for_a_moment=True) == "peek"
    assert word_for(PRESENCE, W.OPEN) == "presented" and word_for(PRESENCE, W.OPEN, True) == "near"
    assert (
        word_for(ROOM, W.SMALL) == "part"
        and word_for(ROOM, W.SMALL, among=("full", "map", "hidden")) == "map"
    )


def test_a_level_a_set_has_no_word_for_takes_the_nearest():
    assert word_for(CARD, W.SMALL) == "label" and word_for(CARD, W.AWAY) is None  # out of sight
    assert word_for(DESK, W.FULL) == "shown" and word_for(DESK, W.STRIP) == "shrunk"
    assert word_for(FOLD, W.HIDDEN) == "folded" and word_for(FOLD, W.FULL) == "open"
    assert word_for(ROOM, W.FULL, among=("full", "strip")) == "full"
    with pytest.raises(ValueError):
        word_for(ROOM, W.OPEN, among=("tall",))
