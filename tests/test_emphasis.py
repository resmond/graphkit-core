"""The window of words that glides along with the voice (qt-graphkit D99)."""

import pytest

from graphkit_core.mwidget import design
from graphkit_core.talk.emphasis import FULL, NEXT, TRAIL, emphasis
from graphkit_core.talk.timing import Stretch

LAST, BEFORE, FIRST = TRAIL

# six words of 0.4 s, one after the other
WORDS = tuple(Stretch(6 * n, 6 * n + 5, 0.4 * n, 0.4 * n + 0.4) for n in range(6))


def levels(now, words=WORDS, **more):
    return {start // 6: level for start, _, level in emphasis(words, now, **more)}


def test_it_begins_with_the_first_word_alone_and_grows_to_five():
    assert (LAST, BEFORE, FIRST) == pytest.approx((0.64, 0.425, 0.21), abs=0.005)
    assert levels(-0.2) == {0: NEXT}
    assert levels(0.2) == {0: FULL, 1: NEXT}
    assert levels(0.6) == {0: LAST, 1: FULL, 2: NEXT}
    assert levels(1.0) == {0: BEFORE, 1: LAST, 2: FULL, 3: NEXT}
    assert levels(1.4) == {0: FIRST, 1: BEFORE, 2: LAST, 3: FULL, 4: NEXT}


def test_it_closes_word_by_word():
    assert levels(2.2) == {2: FIRST, 3: BEFORE, 4: LAST, 5: FULL}
    after = [set(levels(t)) for t in (2.5, 2.7, 3.4)]
    assert after[0] >= after[1] >= after[2] == set() and 5 in after[1]


def test_a_change_is_half_done_when_its_word_is_heard():
    assert levels(0.4)[1] == pytest.approx((NEXT + FULL) / 2)
    assert levels(0.4)[0] == pytest.approx((FULL + LAST) / 2, abs=0.001)


def test_nothing_jumps_even_over_the_shortest_words():
    """In a hundredth of a second no word changes by more than a tenth or so."""
    ends = [0.0, 0.3, 0.36, 0.42, 0.5, 0.9, 1.6]
    words = [Stretch(6 * n, 6 * n + 5, ends[n], ends[n + 1]) for n in range(6)]
    was, highest = {}, {}
    for t in range(-60, 260):
        now = levels(t / 100, words)
        for n in was | now:
            assert abs(now.get(n, 0) - was.get(n, 0)) < 0.12
            highest[n] = max(highest.get(n, 0), now.get(n, 0))
        was = now
    assert min(highest.values()) > 0.5 and highest[0] == highest[4] == highest[5] == FULL


def test_a_pause_lets_the_last_word_sink_and_the_next_rise_just_before_it():
    words = (Stretch(0, 5, 0.0, 0.4), Stretch(6, 11, 2.0, 2.4))
    assert levels(0.3, words)[0] == FULL
    assert levels(1.0, words) == {0: LAST}  # nothing is announced yet
    assert levels(1.8, words)[1] == pytest.approx(NEXT)


def test_no_words_no_light():
    assert emphasis((), 1.0) == ()


def test_the_colours_one_can_choose_are_all_there():
    assert {name for name, _ in design.PATH_CHOICES} < set(design.PATH_LOOKS)
    assert design.path_look("calmer") == "calmer"
    assert design.path_look("plain") == design.path_look(None) == design.PATH_LOOK


def test_the_strip_has_five_schemes_and_none_is_amber():
    names = [name for name, _ in design.STRIP_CHOICES]
    assert len(names) == 5 and set(names) == set(design.STRIP_LOOKS)
    assert not any(look.swatch == "amber" for look in design.STRIP_LOOKS.values())
    assert design.strip_look("violet") == "violet" and design.strip_look(3) == design.STRIP_LOOK
