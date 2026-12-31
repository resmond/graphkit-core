"""Answers to a guide script's questions, kept as JSON lines (2026-12-19)."""

import json
from datetime import datetime

import pytest

from graphkit_core.sequence.answers import AnswerLog, together
from graphkit_core.sequence.script import read_script

SCRIPT = """
kind = "guide script"
title = "Anchor, cell by cell"

[[step]]
name = "corner"
title = "A shrunk panel"
text = "Shrunk, it holds its corner."
question = "Is the corner its anchor?"

[[step]]
name = "end"
title = "The end"
text = "Thank you."
"""


def test_answers_are_appended_and_the_last_one_counts(tmp_path):
    script = read_script(SCRIPT)
    log = AnswerLog(tmp_path / "answers" / "anchor.jsonl", script, "anchor.toml")
    step = script.step("corner")
    log.add(step, "  yes, mostly  ", at=datetime(2026, 12, 19, 12, 0))
    log.add(step, "yes; call the other one focus")
    lines = (tmp_path / "answers" / "anchor.jsonl").read_text().splitlines()
    first = json.loads(lines[0])
    assert first == {
        "script": "Anchor, cell by cell",
        "file": "anchor.toml",
        "step": "corner",
        "title": "A shrunk panel",
        "question": "Is the corner its anchor?",
        "answer": "yes, mostly",
        "at": "2026-12-19T12:00:00",
    }
    assert len(log.read()) == 2 and log.last("corner") == "yes; call the other one focus"
    assert log.last("end") == ""


def test_an_empty_answer_is_not_kept_and_a_bad_line_is_skipped(tmp_path):
    script = read_script(SCRIPT)
    log = AnswerLog(tmp_path / "a.jsonl", script)
    with pytest.raises(ValueError):
        log.add(script.step("corner"), "   ")
    assert not (tmp_path / "a.jsonl").exists() and log.read() == []
    (tmp_path / "a.jsonl").write_text("not json\n")
    log.add(script.step("corner"), "fine")
    assert [a.answer for a in log.read()] == ["fine"]


def test_an_offered_answer_that_was_chosen_is_a_line_with_two_more_fields(tmp_path):
    script = read_script(SCRIPT)
    log, step = AnswerLog(tmp_path / "a.jsonl", script, "anchor.toml"), script.step("corner")
    log.choose(step, "Yes", at=datetime(2026, 12, 31, 12, 0))
    log.choose(step, "No", "  the letters are too small ")
    log.add(step, "on second thought, it is fine")
    first, second, typed = (json.loads(x) for x in (tmp_path / "a.jsonl").read_text().splitlines())
    assert first == {
        "script": "Anchor, cell by cell",
        "file": "anchor.toml",
        "step": "corner",
        "title": "A shrunk panel",
        "question": "Is the corner its anchor?",
        "answer": "Yes",
        "at": "2026-12-31T12:00:00",
        "chosen": "Yes",
        "comment": "",
    }
    assert (second["answer"], second["chosen"], second["comment"]) == (
        "No: the letters are too small",
        "No",
        "the letters are too small",
    )
    assert "chosen" not in typed and "comment" not in typed  # a typed note is as it always was
    assert [a.chosen for a in log.read()] == ["Yes", "No", ""]
    assert log.last("corner") == "on second thought, it is fine" and log.last_chosen("corner") == ""
    log.choose(step, "Yes")
    assert log.last("corner") == "Yes" == log.last_chosen("corner")
    log.withdraw(step)
    assert log.last_chosen("corner") == "" and log.last_chosen("end") == ""
    with pytest.raises(ValueError):
        log.choose(step, "  ")
    assert together("No", "") == "No" and together("", "why") == "why"


def test_a_withdrawn_answer_no_longer_counts_and_stays_in_the_file(tmp_path):
    script = read_script(SCRIPT)
    log, step = AnswerLog(tmp_path / "a.jsonl", script), script.step("corner")
    assert log.withdraw(step) is None and log.read() == []
    log.add(step, "yes")
    log.withdraw(step)
    assert log.last("corner") == "" and [a.answer for a in log.read()] == ["yes", ""]
    log.add(step, "no")
    assert log.last("corner") == "no"
