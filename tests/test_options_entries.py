"""The kinds of entry the options can hold: settings and offered answers are built."""

import pytest

from graphkit_core.options.entries import (
    ANSWER,
    BUILT,
    JUMP,
    KINDS,
    MORE,
    SETTING,
    Entry,
    EntryError,
    answers,
    in_order,
    read,
    setting,
    settings,
)


def test_there_are_four_kinds_and_two_are_built():
    assert KINDS == ("setting", "answer", "more", "jump") and BUILT == ("setting", "answer")
    assert setting("pace") == Entry(SETTING, "pace") and setting("pace").built
    answer = Entry(ANSWER, says="Yes, it is clear")
    more = Entry(MORE, says="Why two distances?")
    jump = Entry(JUMP, says="The decision", to="doc:decisions.md#D107")
    assert answer.built and not any(e.built for e in (more, jump))
    assert settings([setting("pace"), answer, more, setting("down"), jump]) == ("pace", "down")


def test_offered_answers_are_read_and_come_before_the_settings():
    yes, no = read({"kind": "answer", "says": "Yes"}), read({"kind": "answer", "says": "No"})
    assert yes == Entry(ANSWER, says="Yes")
    some = [setting("pace"), yes, setting("down"), no]
    assert answers(some) == (yes, no) and settings(some) == ("pace", "down")
    assert in_order(some) == (yes, no, setting("pace"), setting("down"))


@pytest.mark.parametrize(
    ("entry", "says"),
    [
        ({"kind": "tip"}, "one of setting, answer, more, jump"),
        ({"kind": "setting"}, "names its spread"),
        ({"kind": "answer"}, "says what it offers"),
        ({"kind": "jump", "says": "x"}, "where it goes to"),
    ],
)
def test_an_entry_that_lacks_what_its_kind_needs_says_so(entry, says):
    with pytest.raises(EntryError, match=says):
        Entry(**entry)


def test_a_script_names_a_setting_by_its_name_alone_or_in_a_table():
    assert read("pace") == setting("pace")
    assert read({"name": "pace"}) == read({"kind": "setting", "name": "pace"}) == setting("pace")


@pytest.mark.parametrize(
    "raw",
    [
        {"kind": "more", "says": "Why?"},
        {"kind": "jump", "to": "script:folds-and-places"},
    ],
)
def test_a_kind_that_is_only_defined_is_refused_as_not_built_yet(raw):
    with pytest.raises(EntryError, match=f"of the kind '{raw['kind']}' is not built yet"):
        read(raw)


@pytest.mark.parametrize(
    ("raw", "says"),
    [
        ("", "a name"),
        (3, "a name"),
        ({"kind": "setting", "name": "pace", "colour": "red"}, "has no 'colour'"),
        ({"kind": "setting", "name": 3}, "are texts"),
        # whether a comment goes with an answer is the person's to say, with the pencil
        ({"kind": "answer", "says": "No", "comment": True}, "no 'comment' any more: the person"),
    ],
)
def test_what_cannot_be_read_says_why(raw, says):
    with pytest.raises(EntryError, match=says):
        read(raw)
