"""One set of mouse moves for what floats (D106)."""

import json
from dataclasses import replace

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
    one = replace(one, pinned=True)
    assert F.Floating.from_json(json.loads(json.dumps(one.to_json()))) == one


@pytest.mark.parametrize("bad", [None, 3, {"share": [2, 0], "scale": True, "clear": {"a": 7}}])
def test_nonsense_is_as_at_the_beginning(bad):
    assert F.Floating.from_json(bad) == F.Floating()


# ---- one that folds (D107) ----
def test_the_mouse_resting_on_the_bar_opens_it_and_it_folds_when_that_has_left():
    folds, on = F.Folds(), (5, 5)
    assert not folds.follow(on, 0) and not folds.follow((60, 5), 0.3)  # it passes by
    assert not folds.follow((60, 5), 0.3 + F.RESTS - 0.01) and folds.follow((60, 5), 1)
    assert folds.follow(None, 2) and folds.follow(None, 2 + F.LEAVES - 0.01)
    assert not folds.follow(None, 2.01 + F.LEAVES)


def test_a_pin_keeps_it_open_and_the_icon_folds_it_under_the_mouse():
    folds, on = F.Folds(), (5, 5)
    assert folds.follow(None, 0, pinned=True) and folds.follow(None, 99, pinned=True)
    folds.fold()
    assert not folds.follow(on, 100) and not folds.follow(on, 110)  # the mouse is still there
    folds.follow(None, 111)
    assert not folds.follow(on, 112) and folds.follow(on, 113)
    assert folds.follow(None, 114, held=True) and folds.follow(None, 120, held=True)


@pytest.mark.parametrize("share", [(0, 0), (0, 1), (1, 1), (0.4, 0.7)])
def test_the_open_one_lies_around_the_bar(share):
    wide, bar = (600, 100), (60, 200)
    opened = F.Floating(share).at(ROOM, wide, (0, 1))
    at = F.folded_in(opened, bar, share, ROOM)
    assert opened.x <= at.x and at.x + at.width <= opened.x + opened.width
    straight = F.Floating(share).at(ROOM, bar, (0, 1))
    assert abs(at.x - straight.x) <= 1 and abs(at.y - straight.y) <= 1


def test_the_four_mouse_moves_are_four_asks_through_the_door():
    from graphkit_core.components import words as W
    from graphkit_core.components.door import Door
    from graphkit_core.mwidget import LayoutError, asks
    from graphkit_core.mwidget.kinds import described

    d = described("floating panel")
    assert F.ASKS == {
        F.MOVE: W.PLACE,
        F.SCALE: W.ZOOM_TO,
        F.CLEARER: W.SHOW_THROUGH,
        F.OPTIONS: W.SHOW,
    }
    assert set(F.ASKS.values()) == set(d.takes) == set(asks.FLOAT_OPS)
    read = asks.read_float
    assert read("scriptpath", d, {"op": "show"}).to == W.OPEN
    assert read("scriptpath", d, {"op": "show", "to": "strip", "by": "script"}).by == W.SCRIPT
    assert read("scriptpath", d, {"op": "place", "to": [0.25, 2]}).to == (0.25, 1.0)
    assert read("scriptpath", d, {"op": "zoom", "to": 9}).to == F.SCALES[1]
    assert read("scriptpath", d, {"op": "show through", "to": 0.4}).to == 0.4
    assert read("scriptpath", d, {"op": "show through", "to": 7}).to == F.CLEAREST
    for op, says in (
        ({"op": "show", "to": "full"}, "show: to is one of hidden, strip, open"),
        ({"op": "place", "to": "top-left"}, "place: to is two shares"),
        ({"op": "zoom", "to": "large"}, "zoom: to is a number"),
        ({"op": "show through", "to": True}, "show through: to is a number"),
        ({"op": "size", "to": 3}, "does not take 'size' .it takes show, place, zoom, show through"),
        ({"op": "zoom", "to": 1, "fast": True}, "zoom: does not take fast"),
        ({"op": "zoom", "to": 1, "by": "nobody"}, "by is one of"),
    ):
        with pytest.raises(LayoutError, match=says):
            read("scriptpath", d, op)
    with pytest.raises(LayoutError, match="it takes show"):  # a fold-out is only shown
        read("options", described("fold-out"), {"op": "place", "to": [0, 0]})
    # what the person set is theirs until they ask again; a script's ask on it is refused
    door = Door()
    assert door.ask(read("scriptpath", d, {"op": "place", "to": [0.5, 0.5]}), None) is None
    said = door.ask(
        read("scriptpath", d, {"op": "place", "to": [0, 1], "by": "script"}), (0.5, 0.5)
    )
    assert said is not None and said.why == W.HAND
    door.release("scriptpath", W.PLACE, W.ASKED_AGAIN)  # "reset" asks for the default
    assert (
        door.ask(read("scriptpath", d, {"op": "place", "to": [0, 1], "by": "script"}), None) is None
    )


def test_the_times_of_resting_and_leaving_can_be_said_by_a_description():
    quick, usual = F.Folds(rests=0.1, leaves=0.2), F.Folds()
    for folds in (quick, usual):
        folds.follow((5, 5), 0.0)
    assert quick.follow((5, 5), 0.15) and not usual.follow((5, 5), 0.15)
    assert usual.follow((5, 5), 0.4)
    quick.follow(None, 1.0)
    usual.follow(None, 1.0)
    assert not quick.follow(None, 1.25) and usual.follow(None, 1.25)
    from graphkit_core.see_through import SeeThrough

    panel = SeeThrough(rests=0.1, leaves=0.2)
    assert panel.follow(True, None, 0) and panel.follow(True, (5, 5), 1.0)
    assert not panel.follow(True, (5, 5), 1.15)  # it rested: the person has it back
    panel.follow(True, None, 2.0)
    assert panel.follow(True, None, 2.25)
