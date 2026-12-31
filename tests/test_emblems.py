"""Emblems: letters on the things a note is about (2026-12-31)."""

import pytest

from graphkit_core.emblems import Emblems, letter, number, sign, things
from graphkit_core.mwidget import design as D
from graphkit_core.notes.quick import amend, make_note, markdown


def test_letters_run_from_a_to_z_and_on_and_stand_in_a_circle_in_text():
    assert [letter(n) for n in (0, 1, 25, 26, 27, 51, 52)] == [
        "a",
        "b",
        "z",
        "aa",
        "ab",
        "az",
        "ba",
    ]
    assert all(number(letter(n)) == n for n in range(800))
    assert sign("a") == "\u24d0" and sign("z") == "\u24e9"  # no brackets around a letter
    assert sign("aa") == "aa"  # there is no such character: the letters alone


def test_each_thing_has_its_letter_in_the_order_it_was_attached():
    attached = things(["Sketch", "Paths"], ["view-card/clear-links"])
    assert attached == ["node:Sketch", "node:Paths", "view-card/clear-links"]
    emblems = Emblems()
    assert emblems.follow(attached) == {
        "node:Sketch": "a",
        "node:Paths": "b",
        "view-card/clear-links": "c",
    }
    assert emblems.kept() == {"a": "node:Sketch", "b": "node:Paths", "c": "view-card/clear-links"}


def test_a_letter_stays_as_given_and_is_not_handed_out_again():
    emblems = Emblems()
    emblems.follow(["node:Sketch", "node:Paths", "node:Views"])
    assert emblems.follow(["node:Sketch", "node:Views"]) == {"node:Sketch": "a", "node:Views": "c"}
    assert emblems.kept() == {"a": "node:Sketch", "c": "node:Views"}  # b went with its thing
    more = emblems.follow(["node:Sketch", "node:Views", "node:Drill"])
    assert more["node:Drill"] == "d"  # not b: that was Paths, in what was written meanwhile
    assert emblems.follow(["node:Paths"]) == {"node:Paths": "b"}  # attached again: its own letter


def test_a_note_that_is_taken_up_again_goes_on_from_its_letters():
    emblems = Emblems({"a": "node:Sketch", "c": "node:Views"})
    assert emblems.kept() == {"a": "node:Sketch", "c": "node:Views"}
    assert emblems.follow(["node:Views", "node:Drill"]) == {"node:Views": "c", "node:Drill": "d"}


def test_a_note_keeps_which_letter_stood_for_which_thing():
    emblems = Emblems()
    emblems.follow(things(["Sketch"], ["view-card/clear-links"]))
    note = make_note(
        "a hides b", nodes=["Sketch"], targets=["view-card/clear-links"], letters=emblems.kept()
    )
    assert note.letters == {"a": "node:Sketch", "b": "view-card/clear-links"}
    assert "- letters: a = node:Sketch, b = view-card/clear-links" in markdown([note])
    assert "letters" not in markdown([make_note("plain")])
    later = make_note("a is fine now", targets=["view-card/clear-links"], letters={"b": "x"})
    kept = amend(note, later)  # nothing is selected now: the old node stays, with its letter
    assert kept.nodes == ["Sketch"] and kept.letters == {"a": "node:Sketch", "b": "x"}


def test_the_emblem_has_an_amber_letter_on_a_dark_ground():
    def light(colour: str) -> float:
        r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
        return (r * 299 + g * 587 + b * 114) / 1000

    assert D.EMBLEM["ink"] == D.colour("dark", "agent") == D.EMBLEM["edge"]  # the guide's amber
    assert light(D.EMBLEM["ink"]) - light(D.EMBLEM["ground"]) > 100  # it reads
    assert D.EMBLEM_TEXT == pytest.approx(1.4875) and D.EMBLEM_CORNER in D.RADII
