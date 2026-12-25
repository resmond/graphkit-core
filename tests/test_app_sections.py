"""The Explorer's Journey and Frontiers (projection.app_sections)."""

from dataclasses import replace

from graphkit_core.projection.app_sections import (
    FRONTIERS,
    JOURNEY,
    Choice,
    Frontier,
    JourneyNow,
    ScriptNow,
    frontier_rows,
    journey_rows,
)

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


def test_frontiers_say_where_they_are_heading_and_one_unfolds_to_its_choices():
    some = (
        Frontier("back", "Backstage", "See why", "a debugger", "Ctrl+Shift+K"),
        Frontier(
            "arr", "Arrangement", "Layers", "the View card", choices=(Choice("flat", "Flat"),)
        ),
    )
    head, rows = frontier_rows(some, ())
    assert said([head]) == ["Frontiers 2"] and rows == ()
    _, rows = frontier_rows(some, {FRONTIERS})
    assert said(rows) == ["Backstage a debugger", "Arrangement the View card"]
    assert "Ctrl+Shift+K" in rows[0].tip and rows[0].click.args == ("back",)
    assert rows[1].click.what == "open-frontier"  # the arrow unfolds, the line opens
    _, rows = frontier_rows(some, {FRONTIERS, *rows[1].fold.args})
    assert rows[2].click.args == ("arr", "flat")
