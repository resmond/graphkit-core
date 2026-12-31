"""The Explorer's Journey and Workshop (projection.app_sections)."""

from dataclasses import replace
from types import SimpleNamespace

from graphkit_core.projection.app_sections import (
    JOURNEY,
    WORKSHOP,
    Choice,
    JourneyNow,
    ScriptNow,
    WorkshopPiece,
    journey_rows,
    workshop_rows,
)
from graphkit_core.projection.sections import Sections, kept_sections

NOW = JourneyNow(
    journeys=(Choice("/a.toml", "a"), Choice("/b.toml", "b", True)),
    guesses=(Choice("top", "Overview", True), Choice("qt", "Qt in its parts")),
    scripts=(Choice("/s.toml", "s"), Choice("/t.toml", "t")),
    advances=(Choice("step", "Step by step", True), Choice("on", "Continuous")),
)


def said(rows):
    return [" ".join(t.text for t in r.left if t.text) for r in rows]


def row(rows, name):
    return next(r for r in rows if r.left[0].text == name)


def test_folded_the_journey_line_says_what_is_open():
    head, rows = journey_rows(JourneyNow(), ())
    assert said([head]) == ["Journey"] and rows == ()
    assert said([journey_rows(NOW, ())[0]]) == ["Journey b"]
    run = replace(NOW, script=ScriptNow("/s.toml", "Say more", running=True))
    assert said([journey_rows(run, ())[0]]) == ["Journey Say more, running"]


def test_the_open_journey_unfolds_to_its_guesses_and_scripts_follow_under_a_heading():
    _, rows = journey_rows(NOW, {JOURNEY})
    assert said(rows) == ["a", "b", "Guide scripts Step by step", "s", "t"]
    assert row(rows, "a").click.what == "open-journey" and row(rows, "a").click.args == ("/a.toml",)
    assert row(rows, "b").click.what == "unfold"
    _, rows = journey_rows(NOW, {JOURNEY, *row(rows, "b").click.args})
    assert said(rows)[1:4] == ["b", "Overview", "Qt in its parts"]
    assert row(rows, "Overview").icon != row(rows, "Qt in its parts").icon
    assert row(rows, "Qt in its parts").click.args == ("qt",)
    ways = [a for a in row(rows, "Guide scripts").menu if a and a.what == "script-advance"]
    assert [(a.text, a.on) for a in ways] == [("Step by step (now)", False), ("Continuous", True)]


def test_a_script_is_started_left_taken_up_again_and_closed_from_its_line():
    def line(script):
        return row(journey_rows(replace(NOW, script=script), {JOURNEY})[1], "s")

    assert line(None).click.what == "start-script"
    running = line(ScriptNow("/s.toml", "Say more", running=True))
    assert running.click is None  # a stray click does not end it
    assert [a.what for a in running.acts] == ["leave-script"]
    left = line(ScriptNow("/s.toml", "Say more", resume_at="The change", voice="Prepare: 3 lines"))
    assert left.click.what == "resume-script" and left.left[1].text == "left at The change"
    assert [a.what for a in left.menu if a] == [
        "resume-script", "start-script", "prepare-voice", "close-script",
    ]  # fmt: skip
    elsewhere = replace(NOW, script=ScriptNow("/x.toml", "From elsewhere"))
    assert "From elsewhere" in said(journey_rows(elsewhere, {JOURNEY})[1])


def test_the_workshop_says_where_each_piece_is_heading_and_one_unfolds_to_its_choices():
    some = (
        WorkshopPiece("back", "Backstage", "See why", "a debugger", "Ctrl+Shift+K"),
        WorkshopPiece(
            "arr", "Arrangement", "Layers", "the View card", choices=(Choice("flat", "Flat"),)
        ),
    )
    head, rows = workshop_rows(some, ())
    assert said([head]) == ["Workshop 2"] and rows == ()
    assert head.key == "workshop|head" and head.click.args == (WORKSHOP,)
    _, rows = workshop_rows(some, {WORKSHOP})
    assert said(rows) == ["Backstage a debugger", "Arrangement the View card"]
    assert "Ctrl+Shift+K" in rows[0].tip and rows[0].click.args == ("back",)
    assert rows[0].key == "workshop|back"
    assert rows[1].click.what == "open-workshop"  # the arrow unfolds, the line opens
    assert rows[1].fold.args == ("workshop:arr",)
    _, rows = workshop_rows(some, {WORKSHOP, *rows[1].fold.args})
    assert rows[2].click.what == "choose-workshop" and rows[2].click.args == ("arr", "flat")
    assert rows[2].key == "workshop|arr:flat"


# ---- the names of before 2026-12-28, until the hosts have followed
# (brief-2026-12-28-frontiers-becomes-workshop; these tests go with the aliases)
def test_the_old_names_are_the_new_ones():
    from graphkit_core.projection.app_sections import FRONTIERS, Frontier, frontier_rows

    assert FRONTIERS == WORKSHOP and Frontier is WorkshopPiece and frontier_rows is workshop_rows


def _sections(*args, **kwargs) -> Sections:
    panel = SimpleNamespace(tree=lambda *_a: [])
    return Sections(panel, panel, lambda: None, lambda: "", *args, **kwargs)


def _workshop(sections: Sections):
    return next(v for v in sections.views() if v.name == WORKSHOP)


def test_a_host_that_still_says_frontiers_gets_the_acts_and_keys_it_answers_to():
    some = (WorkshopPiece("arr", "Arrangement", "Layers", "x", choices=(Choice("flat", "Flat"),)),)
    by_name = _sections({WORKSHOP, "workshop:arr"}, frontiers=lambda: some)
    by_place = _sections({WORKSHOP, "workshop:arr"}, None, lambda: some)
    for sections in (by_name, by_place):
        view = _workshop(sections)
        assert said([view.head]) == ["Workshop 1"] and view.head.key == "frontiers|head"
        assert [r.key for r in view.rows] == ["frontiers|arr", "frontiers|arr:flat"]
        assert [r.click.what for r in view.rows] == ["open-frontier", "choose-frontier"]
        assert sections.do(*_act(view.head.click)) and not _workshop(sections).rows  # it folds
    new = _workshop(_sections({WORKSHOP, "workshop:arr"}, workshop=lambda: some))
    assert new.head.key == "workshop|head"
    assert [r.click.what for r in new.rows] == ["open-workshop", "choose-workshop"]


def _act(act):
    return act.what, act.args


def test_a_section_left_unfolded_as_frontiers_is_unfolded_as_workshop():
    assert kept_sections(["journey", "frontiers"]) == [JOURNEY, WORKSHOP]
    assert kept_sections(["workshop", "frontiers", "gone", 3]) == [WORKSHOP]
    assert kept_sections(None) == [] and kept_sections("frontiers") == []
    sections = _sections(kept_sections(["frontiers"]), workshop=lambda: ())
    assert _workshop(sections).open and sections.open_sections() == [WORKSHOP]  # written as today
