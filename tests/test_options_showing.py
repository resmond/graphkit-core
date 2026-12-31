""" "Show me" and "Compare the last two": what is shown, in which order (D105, D106)."""

from graphkit_core.options import Choices
from graphkit_core.options.showing import HOLD, HOLDS, ROUND, TOUR, Showing
from graphkit_core.speaking_box.settings import END, PACE, TOURS, WAY


def test_show_me_goes_there_and_back_and_then_a_round_may_come():
    showing = Showing(Choices((PACE,)), TOURS)
    assert not showing.touring and not showing.home()  # nothing to stop
    showing.begin()
    assert showing.touring and showing.leg == 1
    assert showing.turn() and showing.leg == 2  # now the way back
    assert not showing.turn()  # it was the way back that ended
    assert showing.home() and not showing.touring
    assert showing.after() == ROUND  # the person has looked at their pick


def test_two_picks_that_are_seen_as_it_goes_are_each_shown_there_and_back():
    told, choices = [], Choices((PACE, WAY))
    choices.watch(told.append)
    showing = Showing(choices, TOURS)
    assert showing.compare("way", moves=True) == ""  # there is no pick before
    choices.pick("way", "fade")
    assert showing.compare("way", moves=True) == TOUR
    assert showing.comparing == "way" and choices.now("way") == "ahead"  # the one before, first
    showing.begin()
    assert showing.turn() and showing.home()
    assert showing.after() == TOUR and choices.now("way") == "fade"  # and then this one
    showing.begin()
    assert showing.turn() and showing.home()
    assert showing.after() == "" and not showing.comparing  # no round: nothing was picked
    assert choices.now("way") == "fade" and choices.all()["way"] == "fade"
    assert told == ["way"] * 3  # picked; the one before; this one again


def test_what_is_seen_at_once_stands_for_a_moment_and_then_the_pick_counts_again():
    choices = Choices((END, WAY))
    showing = Showing(choices, TOURS)
    choices.pick("end", "arrow")
    assert showing.compare("end", moves=True) == HOLD and choices.now("end") == "bracket"
    assert HOLDS == 1.6
    showing.end()
    assert choices.now("end") == "arrow" and not showing.comparing
    choices.pick("way", "glide")  # where nothing may move, a way is held as well
    assert showing.compare("way", moves=False) == HOLD and choices.now("way") == "ahead"
    showing.end()
    assert choices.now("way") == "glide"


def test_another_comparison_or_a_stop_ends_the_one_that_runs():
    choices = Choices((END, PACE))
    showing = Showing(choices, TOURS)
    choices.pick("end", "ball")
    choices.pick("pace", "0.75")
    assert showing.compare("end") == HOLD
    assert showing.compare("pace", moves=True) == TOUR  # the first one is over
    assert choices.now("end") == "ball" and choices.now("pace") == "0.45"
    showing.begin()
    showing.end()  # stopped on its way: a step began
    assert showing.home() and choices.now("pace") == "0.75"
    assert showing.after() == ROUND  # and nothing is left of the comparison
    showing.end()  # twice does no harm
