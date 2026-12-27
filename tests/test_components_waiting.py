"""Waiting for events, with a longest wait (qt-graphkit D90; the harvest's rule 21)."""

from graphkit_core.components.waiting import HAPPENED, TIME_UP, Waits


def test_it_goes_on_once_when_everything_it_waits_for_has_happened():
    went = []
    waits = Waits({"the window", "the picture"}, went.append)
    waits.start()
    waits.happened("something else")
    waits.happened("the picture")
    assert went == [] and waits.left == {"the window"}
    waits.happened("the window")
    assert went == [HAPPENED] and waits.went == HAPPENED
    waits.happened("the window")
    waits.time_is_up()  # later: it went on already
    assert went == [HAPPENED]


def test_it_never_hangs_on_what_does_not_come_and_does_not_wait_for_nothing():
    went = []
    waits = Waits({"the picture"}, went.append)
    waits.time_is_up()
    assert went == [TIME_UP]
    waits.happened("the picture")
    assert went == [TIME_UP]
    at_once = Waits((), went.append)
    assert at_once.went == ""
    at_once.start()
    assert went == [TIME_UP, HAPPENED]
