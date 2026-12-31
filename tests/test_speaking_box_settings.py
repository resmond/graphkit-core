"""The spreads of the speaking box: what each begins with, and what a round offers."""

from graphkit_core import see_through
from graphkit_core.options import Choices
from graphkit_core.speaking_box import forms, lines, settings
from graphkit_core.speaking_box.settings import ACROSS, DOWN, PACE
from graphkit_core.speaking_box.stand import OFF
from graphkit_core.speaking_box.travel import PACES


def test_the_pace_begins_where_the_person_left_it():
    offered = [k for k, _ in Choices((PACE,)).offered("pace")]
    assert offered == ["0.3", "0.45", "0.75"]
    assert PACES["0.3"].fastest > PACES["0.45"].fastest > PACES["0.75"].fastest
    assert OFF == (1.5, 0.75)


def test_the_small_form_begins_as_it_was_with_one_to_each_side():
    assert forms.SIZE == 1.0  # fixed: as it was
    assert [k for k, _ in Choices((ACROSS,)).offered("across")] == ["1", "1.5", "2"]
    assert [k for k, _ in Choices((DOWN,)).offered("down")] == ["0.25", "0.75", "1.25"]


def test_each_pick_has_one_of_three_ends():
    assert [s.name for s in settings.OPEN] == ["pace", "across", "down"]
    assert all(s.asked for s in settings.OPEN)
    assert [s.name for s in settings.OF_THE_BOX] == ["way", "end", "small-shows", "look"]
    assert [s.name for s in settings.OF_THE_SCRIPTPATH] == ["depth", "look"]
    assert not any(s.asked for s in (*settings.OF_THE_BOX, *settings.OF_THE_SCRIPTPATH))
    assert settings.FIXED == ("start", "bracket", "small-size", "blur")
    assert not {s.name for s in settings.ALL} & set(settings.FIXED)  # no spread any more
    assert see_through.BLUR == "blurred" and (lines.START, lines.SPAN) == ("best", "whole")


def test_what_a_step_may_not_offer_and_why():
    assert [settings.not_open(n) for n in ("pace", "across", "down")] == ["", "", ""]
    assert {settings.not_open(n) for n in settings.FIXED} == {"fixed"}
    for name in ("way", "end", "depth", "small-shows", "look"):
        assert settings.not_open(name) == "a person's setting"
    assert settings.not_open("something of another host") == ""


def test_the_look_is_a_setting_that_begins_rich():
    assert [k for k, _ in settings.LOOK.options] == ["calmer", "rich", "stronger"]
    assert settings.LOOK.first == "rich" and Choices(settings.ALL).now("look") == "rich"


def test_a_pick_made_before_is_still_there_under_the_same_name():
    kept = {  # as the app's state file has them, with the picks that are fixed now
        "pace": "0.3",
        "across": "2",
        "down": "0.5",
        "way": "glide",
        "end": "arrow",
        "depth": "behind",
        "small-shows": "face",
        "start": "corners",
        "bracket": "half",
        "blur": "sharp",
        "small-size": "1.3",
        "settled": ["pace", "way", "start"],
    }
    choices = Choices(settings.ALL, kept)
    assert choices.all() == {
        "pace": "0.3",
        "across": "2",
        "down": "0.5",
        "way": "glide",
        "end": "arrow",
        "small-shows": "face",
        "look": "rich",
        "depth": "behind",
    }
    assert choices.settled == {"pace", "way"}
