"""The console's form ladder (the owner, 2026-12-19)."""

from graphkit_core.mwidget.forms import (
    ALL,
    CONSOLE_FULL,
    CONSOLE_LEAST,
    ConsoleState,
    console_form,
    least_lines,
)


def test_full_is_as_it_always_was():
    f = console_form(CONSOLE_FULL, ConsoleState())
    assert f.name == "full" and f.input and f.output_lines == ALL and f.useful


def test_constrained_and_empty_shows_only_the_input_line():
    f = console_form(CONSOLE_FULL - 1, ConsoleState())
    assert f.name == "empty" and f.input and f.output_lines == 0 and f.anchor == "input"


def test_the_milestone_is_one_input_line_and_three_output_lines():
    s = ConsoleState(ran=True)
    f = console_form(CONSOLE_LEAST, s)
    assert (f.name, f.input, f.output_lines, f.useful) == ("after-run", True, 3, True)
    assert least_lines("console") == CONSOLE_LEAST == 4 and least_lines("chat") is None


def test_a_run_while_constrained_hides_the_input_until_a_click():
    s = ConsoleState()
    s.start(constrained=True)
    f = console_form(6, s)
    assert f.name == "running" and not f.input and f.output_lines == 6
    assert f.anchor == "latest output"
    s.finish()
    assert console_form(6, s).name == "running" and not console_form(6, s).input  # still gone
    s.clicked()
    assert console_form(6, s).input and console_form(6, s).output_lines == 5


def test_a_run_at_full_size_does_not_hide_the_input_later():
    s = ConsoleState()
    s.start(constrained=False)
    s.finish()
    assert console_form(6, s).name == "after-run"


def test_below_useful_keeps_only_its_content_anchor():
    idle = console_form(2, ConsoleState(ran=True))
    assert (idle.name, idle.input, idle.output_lines, idle.useful) == (
        "below-useful",
        True,
        0,
        False,
    )
    s = ConsoleState()
    s.start(constrained=True)
    busy = console_form(2, s)
    assert not busy.input and busy.output_lines == 2 and busy.anchor == "latest output"


def test_below_useful_after_a_constrained_run_keeps_the_latest_output_until_a_click():
    s = ConsoleState()
    s.start(constrained=True)
    s.finish()
    f = console_form(2, s)
    assert not f.input and f.output_lines == 2 and f.anchor == "latest output"
    s.clicked()
    assert console_form(2, s).input
