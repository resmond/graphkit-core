"""For whom a guide script is told and at which pass: the labels, what a repeat leaves out, and
"Explain again"."""

import pytest
from test_script import Window

from graphkit_core.guide import NEXT, Guide
from graphkit_core.sequence.run import ScriptRun
from graphkit_core.sequence.script import ScriptError, load_script, read_script
from graphkit_core.sequence.telling import (
    FIRST,
    LEVELS,
    PASSES,
    REPEAT,
    Telling,
    TellingError,
    marked,
    told,
)

AGAIN = Telling(pass_=REPEAT)
SCRIPT = """
kind = "guide script"
title = "Rows"
level = "journeyman"
about = "<first>You have not seen this yet.</first> Two questions."
spoken = "<first>This is new.</first> There are two questions."

[[step]]
name = "row"
title = "A row"
target = "lenses.show"
text = "A row gets a **bracket**. <first>An arrow would run into its words.</first>"
spoken = "This is a row. <first>An arrow would run into its words.</first> So I use a bracket."
spoken_more = "<first>A single box keeps its arrow.</first>"
cues = [
    { say = "an arrow", show = ["node:a"] },
    { say = "a bracket", show = ["node:b"] },
]
question = "Is one missing?"

[[step]]
name = "bye"
title = "The end"
text = "Thank you."
"""


def test_the_four_levels_and_the_two_passes_have_their_names():
    assert LEVELS == ("pleb", "able-seaman", "journeyman", "shipwright")
    assert PASSES == (FIRST, REPEAT) == ("first", "repeat")
    assert Telling() == Telling("", FIRST) and Telling().first and not AGAIN.first
    assert Telling("shipwright", REPEAT).level == "shipwright"
    with pytest.raises(TellingError, match="a level is one of pleb, able-seaman"):
        Telling("novice")
    with pytest.raises(TellingError, match="a pass is one of first, repeat"):
        Telling(pass_="second")


@pytest.mark.parametrize(
    ("text", "first", "repeat"),
    [
        ("Nothing is marked.", "Nothing is marked.", "Nothing is marked."),
        ("A. <first>B.</first> C.", "A. B. C.", "A. C."),
        ("<first>Before.</first> After.", "Before. After.", "After."),
        ("Before. <first>After.</first>", "Before. After.", "Before."),
        ("A <first>very</first> wide row.", "A very wide row.", "A wide row."),
        ("Wide <first>and low</first>, so a row.", "Wide and low, so a row.", "Wide, so a row."),
        ("A. <first>B.</first> C. <first>D.</first> E.", "A. B. C. D. E.", "A. C. E."),
        ("A. <first>B.</first> <first>C.</first> D.", "A. B. C. D.", "A. D."),
        ("A. <first>B.</first><first>C.</first> D.", "A. B.C. D.", "A. D."),
        ("One.\n\n<first>Two.</first>\n\nThree.", "One.\n\nTwo.\n\nThree.", "One.\n\nThree."),
        ("<first>All of it.</first>", "All of it.", ""),
    ],
)
def test_a_repeat_leaves_out_what_is_marked_for_the_first_pass(text, first, repeat):
    assert told(text) == told(text, FIRST) == first
    assert told(text, REPEAT) == repeat
    assert marked(text) == (first != repeat)


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("A <first>B", "go in pairs"),
        ("A </first> B", "go in pairs"),
        ("<first>A <first>B</first> C</first>", "go in pairs"),
        ("A <first> </first> B", "nothing stands between"),
    ],
)
def test_marks_that_are_wrong_are_said(text, says):
    with pytest.raises(TellingError, match=says):
        told(text)


def test_a_first_pass_has_all_the_words_and_none_of_the_marks():
    script = read_script(SCRIPT)
    assert script.level == "journeyman" and script.telling == Telling()
    assert script.about == "You have not seen this yet. Two questions."
    assert script.spoken == "This is new. There are two questions."
    row = script.step("row")
    assert row.text == "A row gets a **bracket**. An arrow would run into its words."
    assert row.spoken.endswith("into its words. So I use a bracket.")
    assert row.spoken_more == "A single box keeps its arrow."
    assert [c.say for c in row.cues] == ["an arrow", "a bracket"]
    assert not script.whole and not script.left_out("row")
    assert script.explained("row") == script


def test_a_repeat_has_fewer_words_and_keeps_the_whole_steps_beside_them():
    script = read_script(SCRIPT, AGAIN)
    assert script.telling.pass_ == REPEAT and script.level == "journeyman"
    assert script.about == "Two questions." and script.spoken == "There are two questions."
    row = script.step("row")
    assert row.text == "A row gets a **bracket**."
    assert row.spoken == "This is a row. So I use a bracket."
    assert row.spoken_more == ""  # the rest may be all for the first pass
    assert [c.say for c in row.cues] == ["a bracket"]  # the other one's words are not said
    assert row.question == "Is one missing?" and row.target == "lenses.show"
    assert script.left_out("row") and not script.left_out("bye")
    assert [s.name for s in script.whole] == ["row", "bye"]
    explained = script.explained("row")
    assert explained.step("row") == read_script(SCRIPT).step("row")
    assert not explained.left_out("row") and explained.step("bye") == script.step("bye")


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ('level = "journeyman"', 'level = "expert"', "the script: a level is one of pleb"),
        ('question = "Is one missing?"', 'question = "<first>Is</first> one?"', "every pass"),
        ('text = "Thank you."', 'text = "<first>Thank you.</first>"', "all for the first pass"),
        (
            'text = "Thank you."',
            'text = "Thank you."\ntarget = "a"\n[[step.detour]]\nwhen = "hidden"\n'
            'say = "<first>You hid it.</first> Put it back."',
            "a detour: say is said at every pass",
        ),
        ('text = "Thank you."', 'text = "Thank <first>you."', "step bye: text: .* go in pairs"),
        ("<first>This is new.</first> There", "<first>This is new. There", "the script: spoken"),
    ],
)
def test_a_script_that_marks_wrongly_says_what_is_wrong(old, new, says):
    with pytest.raises(ScriptError, match=says):
        read_script(SCRIPT.replace(old, new, 1))


def test_a_file_is_read_for_a_pass(tmp_path):
    path = tmp_path / "rows.toml"
    path.write_text(SCRIPT, encoding="utf-8")
    assert load_script(path) == read_script(SCRIPT)
    assert load_script(path, AGAIN) == read_script(SCRIPT, AGAIN)


@pytest.fixture
def window():
    return Window()


@pytest.fixture
def guide(window):
    return Guide(window)


CUES = SCRIPT[SCRIPT.index("cues = [") : SCRIPT.index("question = ")]
SHOWN = SCRIPT.replace(CUES, "")  # a display without nodes cannot show them


def begun(window, guide, telling=None):
    run = ScriptRun(read_script(SHOWN, telling), guide)
    run.next()
    window.answer("choice", "Start")
    window.wait()
    return run


def test_on_a_first_pass_there_is_nothing_to_explain_again(window, guide):
    run = begun(window, guide)
    assert window.said[-1][0].endswith("An arrow would run into its words.")
    assert not run.can_explain and not guide.left_out()
    guide.explain()  # nothing happens
    assert run.cursor.at == "row" and len([s for s in window.said if s[1] == "lenses.show"]) == 1


def test_on_a_repeat_the_person_can_have_a_step_explained_again(window, guide):
    run = begun(window, guide, AGAIN)
    assert "Two questions." in window.said[0][0] and "not seen" not in window.said[0][0]
    assert window.said[-1][:3] == ("A row gets a **bracket**.", "lenses.show", (NEXT,))
    assert run.can_explain and guide.left_out()
    guide.explain()
    window.wait()
    assert run.cursor.at == "row"  # the same step, said once more
    assert window.said[-1][0] == "A row gets a **bracket**. An arrow would run into its words."
    assert not run.can_explain and not guide.left_out()  # it has all its words now
    window.answer("choice", NEXT)
    window.wait()
    assert run.cursor.at == "bye" and not run.can_explain  # nothing in it was left out
    run.previous()
    window.wait()
    assert window.said[-1][0].endswith("An arrow would run into its words.")  # it keeps them


def test_every_word_of_a_repeat_can_be_recorded_ahead():
    first = ScriptRun.words_of(read_script(SCRIPT))
    again = ScriptRun.words_of(read_script(SCRIPT, AGAIN))
    assert len(first) == 3 and len(again) == 4  # the step that left something out, twice
    assert again[1][1] == "This is a row. So I use a bracket."
    assert again[3] == first[1]  # and in all its words, for who asks


def test_a_closed_run_takes_its_explaining_with_it(window, guide):
    run = begun(window, guide, AGAIN)
    run.close()
    assert not guide.left_out()
    guide.explain()
    assert run.ended == "Closed"


# ---- the script waits while an answer is typed (``speaking_box.notes``) --------------------------
def test_the_script_waits_while_an_answer_is_typed_and_its_words_go_on_then(
    window, guide, monkeypatch
):
    run, held = begun(window, guide), []
    hold = guide.talk.hold
    guide.talk.hold = lambda: (held.append(True), hold())[1]
    asked = len(window.said)
    guide.attend(True)  # nobody reads it here: there is nothing to stop, and nothing to go on
    guide.attend(True)
    guide.attend(False)
    assert held == [] and len(window.said) == asked and run.cursor.at == "row"
    monkeypatch.setattr(type(guide.talk), "over", property(lambda self: ""))  # it is being read
    guide.attend(True)
    assert held == [True]  # the voice stops at once
    guide.attend(False)  # Enter: the step is said on from where it was
    window.wait()
    assert run.cursor.at == "row" and len(window.said) == asked + 1
    assert window.said[-1][0] == window.said[asked - 1][0]


def test_an_answer_typed_at_one_step_does_not_bring_back_that_step(window, guide, monkeypatch):
    run = begun(window, guide)
    monkeypatch.setattr(type(guide.talk), "over", property(lambda self: ""))
    guide.attend(True)
    run.next()  # the person goes on while they type
    window.wait()
    said = len(window.said)
    guide.attend(False)
    window.wait()
    assert run.cursor.at == "bye" and len(window.said) == said
    run.close()
    guide.attend(True)  # a closed run hears nothing
    assert run.ended == "Closed"
