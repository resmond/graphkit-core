"""Quick notes and super-notes' statement (D68): the draft's tests (drafts/unfolding
test_statement.py and the quick-note parts of test_ladder.py), rewritten against the core, and
the multi-row operations folded in at promotion."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from graphkit_core import notes as N
from graphkit_core.notes import statement as S
from graphkit_core.notes.__main__ import main as notes_cli
from graphkit_core.talk import dictation as D
from graphkit_core.talk.cleaning import NAME, CleanerConfig, clean
from graphkit_core.talk.hearing import HearingConfig

# ---- the statement (drafts/unfolding test_statement.py) ----------------------------------------


def test_commands_shape_the_points():
    s = S.Statement()
    s.take("First thing. Tab. Detail one. Next point. Detail two. Untab. Second thing.", True)
    assert [(p.depth, p.text) for p in s.points] == [
        (0, "First thing."),
        (1, "Detail one."),
        (1, "Detail two."),
        (0, "Second thing."),
    ]
    assert s.markdown() == "1. First thing.\n   a. Detail one.\n   b. Detail two.\n2. Second thing."
    assert all(p.spoken for p in s.points)


def test_a_command_word_inside_a_sentence_is_text_and_a_strong_start_is_flagged():
    ops = S.parse("The tab order is wrong. Tab order matters too.")
    assert [o.kind for o in ops] == ["text"]
    assert ops[0].flag.startswith('starts with "tab"')
    assert S.parse("Tab, the next one.")[0].flag  # a comma: still a sentence starting with tab
    assert S.parse("Untab the rest.")[0].flag.startswith('starts with "untab"')


def test_depth_never_jumps_more_than_one():
    s = S.Statement()
    s.tab()  # nothing before: stays at the top
    s.add("a")
    s.tab()
    s.tab()
    s.add("b")
    assert [p.depth for p in s.points] == [0, 1]


def test_cursor_rewind_inserts_at_the_start():
    s = S.Statement()
    s.take("Two. Next. Three.")
    s.take("Go to start. One.")
    assert [p.text for p in s.points] == ["One.", "Two.", "Three."]
    s.take("Go to end. Four.")
    assert s.points[-1].text == "Four."


def test_move_delete_and_order_keep_depths_sound():
    s = S.Statement()
    s.take("A. Tab. B. Untab. C.")
    s.move(1, 0)  # B (depth 1) to the top: it can only be at depth 0 there
    assert [(p.text, p.depth) for p in s.points] == [("B.", 0), ("A.", 0), ("C.", 0)]
    s.indent(1)
    assert s.points[1].depth == 1
    s.delete(0)
    assert s.points[0].depth == 0
    ids = [p.id for p in s.points]
    s.order(list(reversed(ids)), cursor_after=ids[0])
    assert s.at == 1


def test_checks_before_sending():
    s = S.Statement()
    assert S.check(s)[0].kind == "empty"
    s.take("The first thing you notice in the app. The first thing you notice in the app.")
    s.add("tab stops", flag="starts with tab")
    k = [f.kind for f in S.check(s)]
    assert "repeated" in k and "flagged" in k
    s.add(" ".join(["word"] * (S.LONG + 1)))
    assert "long" in [f.kind for f in S.check(s)]


def test_exceptions_are_counted(tmp_path):
    e = S.Exceptions(tmp_path / "x.jsonl")
    e.log("maybe a command", "tab", "Tab order")
    e.log("maybe a command", "untab")
    e.log("repeated", "x")
    assert S.kinds(e.all()) == {"maybe a command": 2, "repeated": 1}
    assert all(x["ai"] == "exception" for x in e.all())


def test_round_trip():
    s = S.Statement()
    s.take("A. Tab. B.")
    t = S.Statement.from_json(json.loads(json.dumps(s.to_json())))
    assert t.markdown() == s.markdown() and t.at == s.at


def test_undo_and_redo():
    s = S.Statement()
    u = S.Undo()
    u.seen(s.to_json())
    s.take("A.")
    u.seen(s.to_json())
    s.take("Tab. B.")
    u.seen(s.to_json())
    s.edit(1, "B, better.")
    u.seen(s.to_json())
    s = S.Statement.from_json(u.undo())
    assert s.points[1].text == "B."
    s = S.Statement.from_json(u.undo())
    assert [p.text for p in s.points] == ["A."]
    s = S.Statement.from_json(u.redo())
    assert len(s.points) == 2
    u.seen(S.Statement().to_json())  # a new change drops what was ahead
    assert u.redo() is None


def test_settling_a_flag_as_a_command_applies_it():
    s = S.Statement()
    s.take("Bubbles.")
    s.take("Tab order of the panels.")
    assert s.points[1].flag
    flag = s.settle_as(1, "command")
    assert flag.startswith('starts with "tab"')
    assert (s.points[1].text, s.points[1].depth, s.points[1].flag) == (
        "Order of the panels.",
        1,
        "",
    )


def test_markdown_numbering_goes_deep():
    assert [S.label(d, n) for d, n in ((0, 3), (1, 28), (2, 4), (3, 1))] == [
        "3.",
        "ab.",
        "iv.",
        "-",
    ]


# ---- several rows at once (the owner's change at promotion, 2026-12-18) ----------------------


def five() -> S.Statement:
    s = S.Statement()
    s.take("One. Next. Two. Next. Three. Next. Four. Next. Five. Next. Six.")
    return s


def ids(s: S.Statement, *idx: int) -> list[str]:
    return [s.points[i].id for i in idx]


def test_indent_a_selection_together():
    s = five()
    assert s.indent_many(ids(s, 1, 2, 3, 4, 5))  # five rows under the first
    assert [p.depth for p in s.points] == [0, 1, 1, 1, 1, 1]
    assert not s.indent_many(ids(s, 0))  # the first point cannot go deeper
    assert s.indent_many(ids(s, 2, 3))  # a run under the point before it
    assert [p.depth for p in s.points] == [0, 1, 2, 2, 1, 1]
    assert not s.indent_many(ids(s, 2, 3))  # already one under: no deeper
    assert s.markdown().splitlines()[2] == "      i. Three."


def test_indent_runs_apart_and_outdent_together():
    s = five()
    s.indent_many(ids(s, 1, 3, 4))  # two runs: [1] and [3, 4]
    assert [p.depth for p in s.points] == [0, 1, 0, 1, 1, 0]
    assert s.outdent_many(ids(s, 0, 1, 3, 4))  # those at the top stay
    assert [p.depth for p in s.points] == [0] * 6
    assert not s.outdent_many(ids(s, 0, 1))


def test_outdent_keeps_the_rows_below_sound():
    s = five()
    s.indent_many(ids(s, 1, 2, 3))
    s.indent_many(ids(s, 2, 3))
    s.outdent_many(ids(s, 1))  # the parent out: its children may stay one under it
    assert [p.depth for p in s.points] == [0, 0, 1, 2, 0, 0]  # 4 stays under 3


def test_delete_a_selection_keeps_the_cursor_sound():
    s = five()
    s.put(4)  # on "Five."
    assert s.delete_many(ids(s, 1, 2)) == 2
    assert [p.text for p in s.points] == ["One.", "Four.", "Five.", "Six."]
    assert s.current().text == "Five."  # the cursor's point stayed: it stays on it
    assert s.delete_many(ids(s, 2, 3)) == 2  # the cursor's point went: the one before
    assert s.current().text == "Four."
    assert s.delete_many([]) == 0


def test_move_a_selection_together():
    s = five()
    s.indent_many(ids(s, 1, 2))
    moved = ids(s, 1, 2)
    assert s.move_many(moved, 3)  # after "Five." among the rest (One, Four, Five, Six)
    assert [p.text for p in s.points] == ["One.", "Four.", "Five.", "Two.", "Three.", "Six."]
    assert s.current().text == "Three."  # the cursor goes with the last moved
    assert [p.depth for p in s.points] == [0, 0, 0, 1, 1, 0]  # depths kept where sound
    assert s.move_many(moved, 0)  # to the top: they cannot stay under nothing
    assert [(p.text, p.depth) for p in s.points][:2] == [("Two.", 0), ("Three.", 1)]
    assert not s.move_many(moved, 0)  # already there


def test_shift_a_selection_one_place():
    s = five()
    assert s.shift_many(ids(s, 2, 3), -1)
    assert [p.text for p in s.points] == ["One.", "Three.", "Four.", "Two.", "Five.", "Six."]
    assert s.shift_many(ids(s, 1, 2), 1)
    assert [p.text for p in s.points] == ["One.", "Two.", "Three.", "Four.", "Five.", "Six."]


# ---- quick notes (drafts/unfolding test_ladder.py: queue, rules, bubbles) ---------------------


def test_quicknote_queue_and_rules(tmp_path):
    act = N.Activity()
    act.did("Tuning opened", now=100)
    q = N.Queue(tmp_path / "n.jsonl")
    n = N.make_note(
        " why ",
        nodes=["add"],
        tags=["idea"],
        activity=act,
        where="Tuning open",
        state={"a": 1},
        source="qt-graphkit-app @ x",
    )
    q.add(n)
    assert [x.text for x in q.new()] == ["why"]
    assert q.take([n.id]) == 1
    assert q.new() == [] and q.all()[0].status == "taken"
    r = N.Reversal(within=5)
    assert r.seen("option", {"key": "nodes", "old": "slide", "new": "jump"}, 10) is None
    offer = r.seen("option", {"key": "nodes", "title": "Nodes", "old": "jump", "new": "slide"}, 12)
    assert offer and "Nodes" in offer.prompt
    assert r.seen("option", {"key": "glide", "old": "a", "new": "b"}, 13) is None
    assert N.Failure().seen("error", {"error": "KeyError: x"}, 0).text.startswith("[KeyError")
    rules = [N.Reversal(), N.Failure()]
    assert N.offered(rules, "error", {"error": "E"}, 0).rule == "error"


def test_activity_keeps_the_last_few():
    act = N.Activity(keep=3)
    for i in range(5):
        act.did(f"step {i}", now=100 + i)
    assert act.recent(seconds=60, now=110) == ["step 2", "step 3", "step 4"]
    assert act.recent(seconds=2, now=106) == ["step 4"]


def test_bubble_edit_and_delete(tmp_path):
    q = N.Queue(tmp_path / "n.jsonl")
    act = N.Activity()
    a = N.make_note("first", nodes=["add"], activity=act, spoken=True)
    b = N.make_note("second", activity=act)
    q.add(a)
    q.add(b)
    later = N.make_note("first, said better", tags=["idea"], activity=act)
    fixed = N.amend(a, later)
    assert (fixed.id, fixed.when, fixed.nodes, fixed.spoken, fixed.edited) == (
        a.id,
        a.when,
        ["add"],
        True,
        later.when,
    )
    q.replace(fixed)
    q.remove(b.id)
    assert [(n.text, n.tags) for n in q.all()] == [("first, said better", ["idea"])]
    assert q.has(a.id) and not q.has(b.id)


def test_markdown_and_names(tmp_path):
    n = N.make_note("look", targets=["authoring-tuning/nodes"], trigger="rule: error")
    md = N.markdown([n])
    assert "rule: error" in md and "authoring-tuning/nodes" in md
    titles = {"authoring-tuning": "Tuning", "nodes": "Nodes"}
    assert N.target_name("authoring-tuning/nodes", titles) == "Tuning › Nodes"
    assert N.target_name("authoring-tuning/§Node Transition Behaviors", titles).endswith(
        "Node Transition Behaviors"
    )


def test_the_cli_shows_and_takes(tmp_path, capsys):
    folder = N.Folder(tmp_path)
    n = N.make_note("from the window")
    folder.queue.add(n)
    notes_cli(["--folder", str(tmp_path)])
    assert "from the window" in capsys.readouterr().out
    notes_cli(["--folder", str(tmp_path), "--take", n.id])
    notes_cli(["--folder", str(tmp_path)])
    assert "no new notes" in capsys.readouterr().out
    s = S.Statement()
    s.take("A. Tab. B.")
    folder.keep(s)
    folder.exceptions.log("maybe a command", "tab")
    notes_cli(["statement", "--folder", str(tmp_path)])
    out = capsys.readouterr().out
    assert "1. A." in out and "maybe a command" in out
    assert folder.statement().markdown() == s.markdown()
    assert folder.type_size() == 1.0
    folder.keep_type_size(1.25)
    assert folder.type_size() == 1.25


# ---- speech helpers (drafts/unfolding test_ladder.py) ----------------------------------------


def test_silence_is_not_speech():
    assert not D.speaking(b"\x00\x00" * 16000)
    assert D.transcribe(HearingConfig("nowhere:1"), b"\x00\x00" * 16000) == ""


def test_level_and_clipping():
    assert D.level(b"\x00\x00" * 1600) == (0.0, False)
    assert D.level(b"\xff\x7f" * 1600)[1]  # full scale clips


def test_speech_needs_a_server_from_the_settings():
    said = D.speech_here(HearingConfig())
    assert not said.can and "settings" in said.why


def test_the_cleaner_is_named_and_off_without_settings():
    assert NAME == "S1-mini by Superwhisper"
    config = CleanerConfig.read({})
    assert not config.ready
    assert clean(config, "") == ""
    try:
        clean(config, "um so the thing")
    except ValueError as e:
        assert "[cleaner]" in str(e)
    else:
        raise AssertionError("cleaning without a cleaner should fail")
    assert CleanerConfig.read({"url": "http://x:1"}).ready


# ---- what goes with a note, for who reads it later (D85) -------------------------------------


def test_the_last_things_done_go_with_a_note_however_long_ago():
    a = N.Activity()
    a.did("opened the Chat panel", now=0)
    a.did("fit", now=290)
    a.did("fit", now=295)  # still at it: one line
    assert a.last(now=300) == ["opened the Chat panel (5 min before)", "fit"]
    assert a.last(1, now=300) == ["fit"]


def test_context_is_told_and_what_was_missing_is_marked(tmp_path, capsys):
    folder = N.Folder(tmp_path)
    state = {"mood": "toolbuilding", "guide": "First perspective › The picture", "panel": ""}
    note = N.make_note("too small", state=state)
    folder.queue.add(note)
    told = N.markdown(folder.queue.all())
    assert "- mood: toolbuilding\n- guide: First perspective › The picture\n" in told
    assert "panel" not in told and "picture:" not in told and "wanting" not in told
    where = ["--folder", str(tmp_path)]
    assert notes_cli([*where, "--wanting", note.id, "which button?"]) == 0
    assert notes_cli([*where, "--wanting", "nobody", "x"]) == 1
    capsys.readouterr()
    notes_cli(where)
    assert "- context wanting: which button?" in capsys.readouterr().out


def test_a_note_keeps_its_picture_when_changed_and_takes_it_along(tmp_path):
    folder = N.Folder(tmp_path)
    folder.pictures.mkdir()
    picture = folder.pictures / "a.png"
    picture.write_bytes(b"png")
    note = N.make_note("one")
    note.picture = str(picture)
    folder.queue.add(note)
    changed = N.amend(note, N.make_note("two"))
    assert changed.picture == str(picture)
    folder.queue.remove(note.id)
    assert not picture.exists()
    other = tmp_path / "mine.png"  # only what stands with the notes goes with them
    other.write_bytes(b"png")
    note.picture = str(other)
    folder.queue.add(note)
    folder.queue.remove(note.id)
    assert other.exists()


def test_the_mood_is_the_days(tmp_path, capsys):
    folder = N.Folder(tmp_path)
    assert folder.mood() == ""
    notes_cli(["mood", "work-product", "--folder", str(tmp_path)])
    assert capsys.readouterr().out.strip() == "work-product" == folder.mood()
    assert folder.mood(datetime.now().astimezone() + timedelta(days=1)) == ""
    with pytest.raises(ValueError):
        folder.set_mood("cheerful")
