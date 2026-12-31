"""What a person chooses, in rounds on the spot (D105, D106)."""

import pytest

from graphkit_core.options import Choices
from graphkit_core.speaking_box import settings as W
from graphkit_core.speaking_box.settings import ACROSS, DOWN, END
from graphkit_core.speaking_box.travel import FADE


def test_choices_keep_what_was_picked_and_tell_it():
    told = []
    choices = Choices((W.PACE, W.WAY), {"pace": "2", "way": "by train"})
    choices.watch(told.append)
    assert choices.all() == {"pace": "2", "way": W.WAY.first}
    choices.pick("way", FADE)
    choices.pick("way", FADE)
    assert choices.now("way") == FADE and told == ["way"]
    with pytest.raises(ValueError, match="no option"):
        choices.pick("pace", "fast")


# ---- in rounds, on the spot (D106) ----
def said(choices, name="pace"):
    return [k for k, _ in choices.offered(name)]


def test_the_pick_becomes_the_middle_and_then_the_others_come_nearer():
    choices = Choices((W.PACE, W.WAY))
    assert said(choices) == ["0.3", "0.45", "0.75"]
    choices.pick("pace", "1.5")
    choices.next_round("pace")
    assert said(choices) == ["1", "1.5", "2"]
    choices.pick("pace", "2")
    assert said(choices) == ["1", "1.5", "2"]  # nothing moves under the hand
    assert choices.next_round("pace") and said(choices) == ["1.5", "2", "3"]
    assert choices.next_round("pace") and said(choices) == ["1.75", "2", "2.5"]
    assert not choices.next_round("pace")
    choices.pick("pace", "4")  # from elsewhere
    assert said(choices) == ["1.75", "2", "2.5", "4"]
    assert choices.next_round("pace") and said(choices) == ["3", "4"]  # there is no more above
    assert not choices.next_round("way") and len(said(choices, "way")) == 4


def test_two_picks_are_shown_one_after_the_other_and_nothing_is_picked_by_that():
    told, choices = [], Choices((W.PACE,))
    choices.watch(told.append)
    assert choices.before("pace") is None
    choices.pick("pace", "1")
    assert choices.before("pace") == "0.45"
    choices.show("pace", "0.45")
    assert choices.now("pace") == "0.45" and choices.all() == {"pace": "1"}
    choices.show("pace", None)
    assert choices.now("pace") == "1" and told == ["pace"] * 3


def test_a_settled_one_makes_room_for_the_next_and_that_is_kept():
    names = ["pace", "down", "across"]
    choices = Choices((W.PACE, DOWN, ACROSS))
    assert choices.open(names) == ("pace", "down")
    choices.settle("pace")
    assert choices.open(names) == ("down", "across")
    later = Choices((W.PACE, DOWN, ACROSS), choices.kept())
    assert later.open(names) == ("down", "across")
    for name in names[1:]:
        later.settle(name)
    assert later.open(names) == ()
    later.again(names)
    assert later.open(names) == ("pace", "down")


def test_a_persons_setting_is_kept_and_picked_but_not_offered_at_a_step():
    choices = Choices((W.PACE, END, W.WAY))
    assert not END.asked and W.PACE.asked
    assert choices.open(["end", "pace", "way", "nothing of the kind"]) == ("pace",)
    choices.pick("end", "arrow")  # from the options of the box itself
    assert choices.kept()["end"] == "arrow" and choices.before("end") == "bracket"
    assert [k for k, _ in choices.offered("end")] == ["bracket", "arrow", "ball", "fits"]
