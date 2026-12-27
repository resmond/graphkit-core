"""Sharing a window's room, as numbers (qt-graphkit D90): what the app's window worked out."""

from graphkit_core.mwidget.sharing import (
    balanced,
    centred,
    evened,
    first_share,
    narrowed,
    shortens,
)


def test_what_is_docked_on_one_side_is_as_wide_as_what_stands_on_the_other():
    assert balanced(412, 200, 2000) == 412  # whatever stands docked there
    assert balanced(120, 200, 2000) == 200  # never narrower than its least
    assert balanced(0, 200, 2000) == 400  # nothing there: a fifth of the window
    assert balanced(0, 200, 600) == 200
    assert evened(412, 420, 414) == 418  # corrected once, by what is left over on each side


def test_a_side_grows_at_the_start_to_what_its_panel_needs_at_the_least():
    assert first_share(0.2, 400, 520, 0.4) == 0.26
    assert first_share(0.2, 400, 1200, 0.4) == 0.4  # to at most a share of the window
    assert first_share(0.2, 400, 380, 0.4) == 0.2  # wide enough: it keeps its share
    assert first_share(0.2, 0, 380, 0.4) == 0.2  # not shown yet: nothing to go by


def test_the_words_in_a_bar_shorten_when_a_message_would_have_too_little():
    assert shortens(900, 120, 1000) and not shortens(880, 120, 1000)


def test_a_card_in_the_middle_and_one_that_narrows_beside_another():
    assert centred((1600, 900), (1100, 700), 20) == (250, 100, 1100, 700)
    assert centred((1000, 600), (1100, 700), 20) == (20, 20, 960, 560)
    tried = []

    def fits(size):
        tried.append(size)
        return size[0] <= 980

    assert narrowed(1100, 560, 60, lambda w: 2000 - w, fits) == (980, 1020)
    assert [w for w, _ in tried] == [1100, 1040, 980]
    assert narrowed(1100, 560, 60, lambda w: 100, lambda size: False) == (560, 100)
    assert narrowed(500, 560, 60, lambda w: 100, lambda size: False) == (500, 100)  # as it is
