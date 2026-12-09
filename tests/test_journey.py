"""Journey files (experimental): guesses, each with the view that shows it."""

import pytest

from graphkit_core.journey import JourneyError, guess_text, load_journey, parse_journey

GOOD = """
name = "from-top-to-[x]"
description = "Down from the top"

[[guesses]]
name = "overview"
label = "Overview"
question = "What does the top look like?"
answer = "Layers."
chat = "The components on screen."
needs = ["Line width from data"]
perspective = "perspectives/components.toml"
params = { split_qt = false }
select = ["Component:Gui"]
panels = { show = ["properties"], hide = ["cypher"] }

[[guesses]]
name = "plain"
label = "Plain"
answer = "As it is."
perspective = "saved-name"
"""


def test_a_journey_file_and_its_guesses(tmp_path):
    p = tmp_path / "j.toml"
    p.write_text(GOOD)
    j = load_journey(p)
    assert j.name == "from-top-to-[x]" and j.path == p.resolve()
    g = j.guess("overview")
    assert g.perspective == str(tmp_path / "perspectives" / "components.toml")
    assert g.params == {"split_qt": False} and g.select == ("Component:Gui",)
    assert g.show_panels == ("properties",) and g.hide_panels == ("cypher",)
    assert j.guess("plain").perspective == "saved-name"  # a saved perspective's name
    text = guess_text(g)
    assert text.startswith("**Question.** What does the top look like?")
    assert "**What the chat would be told.**" in text and "- Line width from data" in text
    with pytest.raises(KeyError, match="no guess"):
        j.guess("nope")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"colour": 1}, "unknown keys"),
        ({"label": ""}, "label: required"),
        ({"panels": {"show": ["map"]}}, "unknown; one of"),
        ({"panels": {"show": ["lenses"], "hide": ["lenses"]}}, "shown and hidden"),
        ({"select": "Component:Gui"}, "a list of text"),
        ({"params": 3}, "params: a table"),
    ],
)
def test_bad_guesses_are_reported_with_their_place(change, message):
    g = {"name": "a", "label": "A", "answer": "x"} | change
    with pytest.raises(JourneyError, match=message):
        parse_journey({"name": "j", "guesses": [g]})


def test_a_journey_needs_named_guesses_once_each():
    with pytest.raises(JourneyError, match="at least one"):
        parse_journey({"name": "j"})
    g = {"name": "a", "label": "A", "answer": "x"}
    with pytest.raises(JourneyError, match="used twice"):
        parse_journey({"name": "j", "guesses": [g, g]})
