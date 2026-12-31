"""The answer box of the speaking box, and what the options of the box say (2026-12-31)."""

import pytest

from graphkit_core.options import Choices
from graphkit_core.options.entries import ANSWER, Entry
from graphkit_core.speaking_box import notes as N
from graphkit_core.speaking_box import offers as O
from graphkit_core.speaking_box import settings as S


def test_it_is_one_line_until_it_is_in_use_and_then_three_with_one_kept_empty():
    assert (N.lines(False), N.typed(False)) == (1, 1)
    assert (N.lines(True), N.typed(True)) == (3, 2)  # the line below the typed one stays empty
    assert N.lines(True) - N.typed(True) == N.SPARE == 1


@pytest.mark.parametrize(
    ("text", "in_use", "folds"),
    [("", False, True), ("  \n", False, True), ("", True, False), ("An answer.", False, False)],
)
def test_it_folds_back_only_when_it_is_left_empty(text, in_use, folds):
    assert N.folds(text, in_use) == folds


def test_what_holds_it_is_twice_as_wide_while_an_answer_is_typed_and_a_kept_one_says_saved():
    assert N.width(360, False) == 360 and N.width(360, True) == 720
    assert N.says("") == N.says("  ") == "Leave a comment"
    assert N.says("It is clear.") == "Saved"
    assert N.says("It is clear.", open_=True) == N.says("", open_=True) == ""  # taken up: nothing


def test_the_button_that_goes_on_reads_save_while_something_typed_is_not_kept():
    assert N.button("Next", "") == N.button("Next", "  \n") == "Next"
    assert N.button("Next", "It is clear.") == "Save" and N.saves("It is clear.")
    assert N.button("Next", "It is clear.", "It is clear.") == "Next"  # that is what is kept
    assert N.button("Next", "It is clear, mostly.", "It is clear.") == "Save"
    assert not N.saves("", "It is clear.")  # emptied: it goes on again


def test_offered_answers_stand_where_the_box_takes_the_answer_and_a_click_goes_on():
    yes, no = Entry(ANSWER, says="Yes"), Entry(ANSWER, says="No")
    assert O.offered((yes, no), takes_notes=True, elsewhere=False) == (yes, no)
    assert O.offered((yes, no), takes_notes=True, elsewhere=True) == ()  # another window asks
    assert O.offered((yes, no), takes_notes=False, elsewhere=False) == ()  # nothing is kept
    assert O.goes_on(False, ("Next",))  # one click for every yes
    assert not O.goes_on(True, ("Next",))  # the pencil is on: a comment goes with it
    assert not O.goes_on(False, ())  # the step waits for something else: the click only keeps
    assert O.tip(False, ("Next",)) == O.TIP_GOES_ON and O.tip(False, ()) == O.TIP
    assert O.tip(True, ("Next",)) == O.TIP_COMMENT == O.tip(True, ())


def test_an_option_says_what_it_does():
    assert S.PACE.says("0.45") == "as it began" and S.PACE.first == "0.45"
    assert [S.paced(k, "0.45") for k in ("0.1", "0.3", "0.6", "0.85", "1", "4")] == [
        "78% quicker",
        "33% quicker",
        "33% slower",
        "89% slower",
        "2.2 times as long",
        "8.9 times as long",
    ]
    assert len({says for _key, says in S.PACE.options}) == len(S.PACE.options)  # no two the same
    assert S.ACROSS.says("1.5") == "1.5 inch to the side"
    assert S.DOWN.says("0.25") == "0.25 inch above or below"
    assert [key for key, _ in S.ACROSS.options][:3] == ["0.5", "0.75", "1"]  # the keys are as kept


def test_the_menu_of_the_box_offers_what_is_still_open():
    assert [s.name for s in S.OPEN] == ["pace", "across", "down"]
    assert all(s.asked for s in S.OPEN) and S.ZONES == "Show quiet zones"
    choices = Choices(S.ALL, {"pace": "0.3"})  # a pick that was kept is still one of them
    assert choices.now("pace") == "0.3" and dict(choices.offered("pace"))["0.3"] == "33% quicker"
