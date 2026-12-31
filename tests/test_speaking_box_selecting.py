"""A question that asks the person to select nodes (2026-12-31)."""

import json

import pytest

from graphkit_core.sequence.answers import AnswerLog
from graphkit_core.sequence.script import ScriptError, read_script
from graphkit_core.speaking_box.selecting import (
    FULL,
    Select,
    SelectError,
    Selection,
    asks,
    label,
    read,
)

OF = ("node:shapes", "node:sketch", "node:paths", "node:views")
SCRIPT = """
kind = "guide script"
title = "Select"

[[step]]
name = "two"
title = "Two of four"
text = "Four parts are lit."
question = "Which two would you look at first?"
select = { of = ["node:shapes", "node:sketch", "node:paths", "node:views"], count = 2 }

[[step]]
name = "end"
title = "The end"
text = "Thank you."
"""


def test_exactly_so_many_are_selected_each_with_a_letter_that_stays():
    s = Selection(Select(OF, 2))
    assert not s.full and s.letters() == {}
    assert s.toggle("node:sketch") and s.toggle("node:views") and s.full
    assert s.letters() == {"node:sketch": "a", "node:views": "b"}
    assert not s.toggle("node:paths") and len(s.picked) == 2  # as many as are asked for
    assert not s.toggle("node:other")  # not one of those that may be selected
    assert s.toggle("node:sketch") and not s.full  # taken back
    assert s.toggle("node:paths") and s.kept() == {"b": "node:views", "c": "node:paths"}
    assert s.toggle("node:paths") and s.toggle("node:sketch")  # again: it has its letter back
    assert s.kept() == {"b": "node:views", "a": "node:sketch"}
    assert s.said() == "\u24d1 views, \u24d0 sketch"
    assert label("a", "Sketch") == "a) Sketch"  # on its label at the speaking box


@pytest.mark.parametrize(
    ("raw", "says"),
    [
        ("node:a", "a table with of and count"),
        ({"of": ["node:a"], "count": 1, "more": 1}, "a table with of and count"),
        ({"of": "node:a", "count": 1}, "of is a list"),
        ({"of": ["node:a"], "count": "1"}, "count is a whole number"),
        ({"of": [], "count": 1}, "1 to 26 nodes"),
        ({"of": ["card:view"], "count": 1}, "names nodes"),
        ({"of": ["node:a", "node:a"], "count": 1}, "twice"),
        ({"of": ["node:a", "node:b"], "count": 3}, "1 to 2 of its nodes, not 3"),
    ],
)
def test_what_cannot_be_asked_says_why(raw, says):
    with pytest.raises(SelectError, match=says):
        read(raw)


def test_a_step_asks_to_select_and_goes_on_once_so_many_are_selected():
    step = read_script(SCRIPT).steps[0]
    assert step.select == Select(OF, 2) and step.around.select == step.select
    assert set(OF) <= set(step.around.names) and set(OF) <= set(step.keeps)  # lit, and kept clear
    assert step.needs == FULL and step.missing == asks(step.select)
    assert step.missing == "Select 2 of the 4 lit nodes first: each gets a letter."
    assert read_script(SCRIPT).steps[1].select is None
    for wrong, says in (
        ('question = "Which two would you look at first?"\n', "select goes with a question"),
        ("count = 2", "count = 9"),
    ):
        with pytest.raises(ScriptError, match="step two: select"):
            read_script(SCRIPT.replace(wrong, says if "=" in says and "count" in says else ""))
    both = 'options = [{ kind = "answer", says = "Yes" }]\nselect'
    with pytest.raises(ScriptError, match="asks to select or offers answers, not both"):
        read_script(SCRIPT.replace("select", both, 1))


def test_the_answer_keeps_which_letter_stood_for_which_node(tmp_path):
    script = read_script(SCRIPT)
    log, step = AnswerLog(tmp_path / "a.jsonl", script), script.steps[0]
    log.add(step, "a hides b", selected={"a": "node:sketch", "b": "node:views"})
    log.add(script.steps[1], "nothing selected here")
    first, second = (json.loads(x) for x in (tmp_path / "a.jsonl").read_text().splitlines())
    assert first["selected"] == {"a": "node:sketch", "b": "node:views"} and "selected" not in second
    assert log.last_selected("two") == {"a": "node:sketch", "b": "node:views"}
    assert log.last_selected("end") == {} and log.read()[0].selected == first["selected"]
