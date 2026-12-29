"""A step of the trail in plain words, for Step back."""

import pytest

from graphkit_core.perspective.trail import Step, in_words, undone


@pytest.mark.parametrize(
    "op, args, says",
    [
        ("fit_all", {}, "Fit graph"),
        ("use", {"perspective": "Node in the middle"}, "The view Node in the middle"),
        ("use", {"perspective": None}, "Leave the view"),
        ("rule_set", {"name": "Calls"}, "Show as Calls"),
        ("follow_changes", {"on": False}, "Follow changes, off"),
        ("viewpoint", {"name": "front"}, "The viewpoint front"),
        ("tune", {"path": "view.zoom", "before": 1, "after": 2}, "A setting (view.zoom)"),
        ("query", {"params": {}}, "Query"),  # without its name: still words
        ("a_new_one", {}, "A new one"),
    ],
)
def test_in_words(op, args, says):
    assert in_words(Step(op, args)) == says


def test_undone_says_when_there_is_nothing_to_see():
    step = Step("fit_all")
    assert undone(step, True) == "Undid “Fit graph”."
    assert undone(step, False) == "Undid “Fit graph”. The view looks the same."
