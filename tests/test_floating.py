"""One set of mouse moves for what floats (D106)."""

import json

import pytest

from graphkit_core import floating as F
from graphkit_core.space import Rect

ROOM = Rect(10, 10, 1000, 800)


def test_what_a_press_and_the_wheel_mean():
    assert F.press(F.LEFT) == F.MOVE and F.press(F.RIGHT, ctrl=True) == F.OPTIONS
    # with Ctrl a left click picks one more, in graphs and lists; a right one alone is a menu's
    assert F.press(F.LEFT, ctrl=True) == F.press(F.RIGHT) == F.press(F.LEFT, alt=True) == ""
    assert F.wheel(ctrl=True) == F.SCALE and F.wheel(alt=True) == F.CLEARER
    assert F.wheel() == F.wheel(ctrl=True, alt=True) == F.wheel(ctrl=True, shift=True) == ""


def test_it_keeps_its_edge_in_a_window_of_another_size():
    one = F.Floating()
    assert one.at(ROOM, (200, 100), (0, 1)) == Rect(10, 710, 200, 100)
    right = one.moved(ROOM, Rect(5000, 10, 200, 100))
    assert right.at(ROOM, (200, 100), (0, 1)) == Rect(810, 10, 200, 100)
    assert right.at(Rect(0, 0, 500, 400), (200, 100), (0, 1)) == Rect(300, 0, 200, 100)
    assert right.at(Rect(0, 0, 100, 50), (200, 100), (0, 1)) == Rect(0, 0, 100, 50)


def test_it_is_scaled_and_made_clearer_within_bounds():
    one = F.Floating()
    assert one.scaled(1).scale == 1.1 and one.scaled(-99).scale == F.SCALES[0]
    clearer = one.clearer("gives", 0.55, -1)
    assert clearer.clear_in("gives", 0) == 0.6 and clearer.clear_in("front", 0.2) == 0.2
    assert one.clearer("gives", 0.55, 99).clear_in("gives", 1) == 0
    assert one.clearer("gives", 0.55, -99).clear_in("gives", 0) == F.CLEAREST


def test_what_is_kept_comes_back_and_nonsense_does_not():
    one = F.Floating().moved(ROOM, Rect(300, 200, 100, 100)).scaled(3).clearer("front", 0, -4)
    assert F.Floating.from_json(json.loads(json.dumps(one.to_json()))) == one


@pytest.mark.parametrize("bad", [None, 3, {"share": [2, 0], "scale": True, "clear": {"a": 7}}])
def test_nonsense_is_as_at_the_beginning(bad):
    assert F.Floating.from_json(bad) == F.Floating()
