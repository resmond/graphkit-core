"""Exhibits: places, the part shown, the page, versions, comments, the desk and its tools."""

import json
import stat

import pytest

from graphkit_core.exhibit import (
    Author,
    Checkouts,
    CommentError,
    CommentStore,
    Desk,
    ExhibitError,
    Lines,
    Look,
    Origin,
    PlaceError,
    Shade,
    code_exhibit,
    exhibit_tools,
    parse_place,
)
from graphkit_core.exhibit.comments import ANSWERED, DROPPED, OPEN, RESOLVED, find_again
from graphkit_core.exhibit.model import MAX_SHOWN
from graphkit_core.exhibit.page import (
    Note,
    code_column,
    code_page,
    event_of,
    event_url,
    visible,
)
from graphkit_core.exhibit.sources import compare, editor_step
from graphkit_core.tools import DirectTools

CODE = """\
#include <vector>

/* Counts
   things */
int count(const std::vector<int>& things)
{
    int touched = 0;
    for (int t : things) {
        touched += t < 3 && t > 0;
    }
    return touched;
}

int other()
{
    return 2;
}
""".splitlines()
ORIGIN = Origin("src/count.cpp", 5, 12, "Demo::count", "demo", "abc1234", "demo:count")
ADA = Author("Ada")
BOT = Author("a model", "agent")


def ex(content=CODE, origin=ORIGIN, **more):
    return code_exhibit(content, origin, **more)


# ---- places ------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text", ["lines=1758", "lines=1757-1759", "lines=1758;text=touched", "lines=3;text=a;b = c:d"]
)
def test_a_place_reads_back_as_it_was_written(text):
    assert str(parse_place(text)) == text


@pytest.mark.parametrize(
    "text",
    ["", "1758", "lines=0", "lines=5-3", "lines=a", "line=4", "lines=3;text=", "lines=3;x=1"],
)
def test_what_is_not_a_place_is_refused_with_the_forms(text):
    with pytest.raises(PlaceError):
        parse_place(text)


def test_a_place_is_checked_against_the_file():
    assert ex().check(Lines(6, 9, "touched")) == Lines(7, 7, "touched")  # the line it is on
    with pytest.raises(PlaceError, match="17 lines"):
        ex().check(Lines(90, 90))
    with pytest.raises(PlaceError, match="not on line 9"):
        ex().check(Lines(9, 9, "nowhere"))
    # the word itself before a part of another word
    assert code_exhibit(["tt t"], Origin("a", 1, 1)).check(Lines(1, 1, "t")).text == "t"


# ---- the part shown ------------------------------------------------------------------------------
def test_a_function_is_shown_with_lines_around_it_and_more_on_request():
    long = [f"line {n}" for n in range(1, 5001)]
    e = ex(long, Origin("a.txt", 1000, 1020))
    assert e.shown == Lines(994, 1026) and (e.above, e.below) == (993, 3974)
    assert e.more_above().shown == Lines(954, 1026)
    for _ in range(40):
        e = e.more_below()
    assert e.shown.last - e.shown.first == MAX_SHOWN - 1  # never all of it: the top goes
    far = e.including(Lines(4000, 4001))
    assert 4000 in far.shown and e.shown.last not in far.shown
    huge = ex(long, Origin("a.txt", 1, 5000))
    assert huge.shown == Lines(1, MAX_SHOWN)


def test_shades_have_a_role_and_must_be_in_the_file():
    e = ex(shades=[Shade(Lines(9, 9), "evidence", "counts")])
    assert e.shades[0].why == "counts"
    with pytest.raises(ExhibitError, match="evidence, doubt, focus"):
        Shade(Lines(1, 1), "red")
    with pytest.raises(PlaceError):
        ex(shades=[Shade(Lines(99, 99), "doubt")])


# ---- the page ----------------------------------------------------------------------------------
def test_each_line_is_a_paragraph_with_its_number_and_a_link():
    e = ex()
    page = code_page(e)
    assert page.count("<p ") == len(CODE)  # all of this small file, nothing more to show
    assert '<a href="ev:line:9"' in page and "-qt-user-state:9" in page
    assert "<table" not in page  # full-width shading draws nothing in a table
    big = code_page(ex([f"l{n}" for n in range(900)], Origin("a.txt", 400, 410)))
    assert "ev:more:above" in big and "Show more below (484 more lines)" in big


def test_nothing_in_the_file_is_html_and_columns_stay():
    nasty = ['<a href="http://x/">&amp;</a><img src="file:///x">', "a\x0cb c‮d\te", "&<>"]
    page = code_page(code_exhibit(nasty, Origin("x.cpp", 1, 3)))
    assert "<img" not in page and 'href="http' not in page and "&amp;amp;" in page
    assert " " not in page and "\x0c" not in page and "‮" not in page
    assert visible(nasty[1]) == "a�b�c�d\te"
    noted = code_page(ex(), notes=[Note(5, "a/b", "<b>me", "<script>\nx", [("drop", "Drop")])])
    assert "<script" not in noted and "ev:note:a%2Fb/drop" in noted


def test_a_comment_opened_above_the_part_shown_keeps_its_colour():
    text = ["/*", *["inside words"] * 30, "*/", "int a;"]
    page = code_page(code_exhibit(text, Origin("a.cpp", 20, 21)))
    row = page.split("-qt-user-state:20")[1].split("</p>")[0]
    assert "inside words</span>" in row


def test_events_read_back():
    assert event_of(event_url("note", "a/b:c", "edit")).id == "a/b:c"
    assert event_of("ev:line:12").kind == "line" and event_of("ev:note:x/edit").action == "edit"
    assert event_of("https://example.org") is None and event_of("ev:line") is None
    assert code_column(ex()) == 4 + 4 + 2


# ---- versions ------------------------------------------------------------------------------------
def test_versions_are_the_same_moved_or_changed():
    assert compare(ex(), CODE).state == "same"
    moved = compare(ex(), ["// new", *CODE])
    assert (moved.state, moved.by) == ("moved", 1)
    assert compare(ex(), [*CODE[:8], "    x();", *CODE[9:]]).state == "changed"
    assert compare(ex(), None).state == "missing"


@pytest.fixture
def repo(tmp_path):
    import subprocess

    root = tmp_path / "checkout"
    (root / "src").mkdir(parents=True)

    def git(*args):
        who = ("-c", "user.name=t", "-c", "user.email=t@example.org")
        out = subprocess.run(
            ["git", "-C", str(root), *who, *args], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()

    def commit(lines):
        (root / "src" / "count.cpp").write_text("\n".join(lines) + "\n")
        git("add", ".")
        git("commit", "-qm", "x")
        return git("rev-parse", "--short=10", "HEAD")

    git("init", "-q")
    first = commit(CODE)
    second = commit(["// new", *CODE])
    third = commit(["// new", *CODE[:8], "    x();", *CODE[9:]])
    return root, first, second, third


def test_the_origin_line_says_how_the_graph_stands(repo):
    root, first, second, third = repo
    from dataclasses import replace

    at = {"rev": first}
    files = Checkouts({"demo": root}, lambda project: at["rev"])
    e = files.open(replace(ORIGIN, revision=f"v1-2-g{first}"))
    assert files.standing(e) == "the graph's revision"
    at["rev"] = second
    assert files.standing(e).endswith("but at lines 6 to 13")
    at["rev"] = third
    assert files.standing(e).startswith("DIFFERENT")
    at["rev"] = None
    assert "not known" in files.standing(e)
    with pytest.raises(ExhibitError, match="no checkout is set for project q"):
        files.open(replace(ORIGIN, project="q"))
    with pytest.raises(ExhibitError, match="not in the checkout at --output"):
        files.open(replace(ORIGIN, revision="--output=x"))  # never an option for git
    with pytest.raises(ExhibitError, match="not in the checkout"):
        files.open(replace(ORIGIN, file="../../etc/hosts", revision=""))


def test_the_editor_opens_the_working_copy_and_says_when_it_differs(repo):
    from dataclasses import replace

    root, first, second, third = repo
    files = Checkouts({"demo": root})
    e = files.open(replace(ORIGIN, revision=first))
    step = editor_step(e, 7, files, "/usr/bin/code")
    path = str((root / "src" / "count.cpp").resolve())
    assert step.command == ("/usr/bin/code", "--goto", f"{path}:8")
    assert "different" in step.note and "Line 7 is line 8" in step.note
    assert "may be another line" in editor_step(e, 9, files, "code").note
    same = files.open(replace(ORIGIN, revision=third))
    assert editor_step(same, 7, files, "code").note == ""
    assert "not found" in editor_step(e, 7, files, "").why
    gone = files.open(replace(ORIGIN, revision=first))
    (root / "src" / "count.cpp").unlink()
    assert "not in a working copy" in editor_step(gone, 7, files, "code").why


# ---- comments ----------------------------------------------------------------------------------
@pytest.fixture
def store(tmp_path):
    ticks = iter(range(100))
    return CommentStore(tmp_path / "comments", lambda: f"2026-12-12T10:00:{next(ticks):02}+00:00")


def test_a_comment_is_kept_private_and_every_change_stays_in_the_file(store):
    c = store.add(ex(), Lines(9, 9, "touched"), "Why 3?", ADA, "question")
    path = store.path("demo", "src/count.cpp")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    store.edit(c.id, "Why below 3?", ADA)
    answered = store.answer(c.id, "It is the number of axes.", BOT)
    assert answered.state == ANSWERED and answered.text == "Why below 3?" and answered.edited
    assert store.answer(c.id, "And planes?", ADA).state == OPEN  # their own follow-up
    done = store.set_state(c.id, RESOLVED, ADA)
    assert done.state == RESOLVED and [r.author.kind for r in done.replies] == ["agent", "person"]
    assert "Why 3?" in path.read_text() and len(path.read_text().splitlines()) == 5
    again = CommentStore(store.root).of("demo", "src/count.cpp")
    assert again == [done] and again[0].place == Lines(9, 9, "touched")
    assert again[0].revision == "abc1234" and again[0].uid == "demo:count"


def test_an_agent_never_resolves_edits_or_drops(store):
    mine = store.add(ex(), Lines(9, 9), "mine", ADA)
    theirs = store.add(ex(), Lines(9, 9), "theirs", BOT, "doubt")
    for act in (
        lambda: store.edit(mine.id, "x", BOT),
        lambda: store.set_state(mine.id, RESOLVED, BOT),
        lambda: store.set_state(theirs.id, DROPPED, BOT),
    ):
        with pytest.raises(CommentError, match="only the person"):
            act()
    with pytest.raises(CommentError, match="stays as it was written"):
        store.edit(theirs.id, "put words in its mouth", ADA)
    assert store.set_state(theirs.id, DROPPED, ADA, "not so").reason == "not so"
    with pytest.raises(CommentError, match="dropped"):
        store.answer(theirs.id, "but", BOT)


def test_a_forged_event_in_the_file_changes_nothing(store):
    c = store.add(ex(), Lines(9, 9), "mine", ADA)
    path = store.path("demo", "src/count.cpp")
    bad = {"id": c.id, "at": "x", "by": "m", "kind": "agent", "event": "state", "state": DROPPED}
    with path.open("a") as f:
        f.write(json.dumps(bad) + "\n{cut off")
    assert store.get(c.id).state == OPEN
    later = store.add(ex(), Lines(10, 10), "after a cut-off line", ADA)  # on a line of its own
    assert [x.id for x in store.of("demo", "src/count.cpp")] == [c.id, later.id]


def test_comments_with_nothing_to_say_or_nowhere_to_stand_are_refused(store):
    with pytest.raises(CommentError, match="empty"):
        store.add(ex(), Lines(9, 9), "  ", ADA)
    with pytest.raises(CommentError, match="17 lines"):
        store.add(ex(), Lines(99, 99), "x", ADA)
    with pytest.raises(CommentError, match="question"):
        store.add(ex(), Lines(9, 9), "x", ADA, "rant")
    assert not store.root.exists()


def again(store, place, content):
    return find_again(store.add(ex(), place, "x", ADA), content)


def test_a_comment_finds_its_text_again(store):
    assert again(store, Lines(9, 9), CODE).place == Lines(9, 9)
    found = again(store, Lines(8, 9, ""), ["// a", "// b", *CODE])
    assert found.moved and found.place == Lines(10, 11)
    # the text alone, when it is the only one and near
    around = [*CODE[:7], "    for (auto t : things) {", CODE[8], "        more();", *CODE[9:]]
    assert again(store, Lines(9, 9), around).place == Lines(9, 9)


def test_a_comment_is_detached_rather_than_guessed(store):
    changed = [*CODE[:8], "        touched += t;", *CODE[9:]]
    assert "no longer" in again(store, Lines(9, 9), changed).why
    # a lone brace: the text is there, but that says nothing
    assert again(store, Lines(12, 12), CODE[:8]).place is None
    braces = again(store, Lines(12, 12), ["// x", "int a()", "{", "}", "", "int b()", "{", "}"])
    assert braces.place is None and "lines 4, 8" in braces.why
    # the same text with the same lines around it, twice, and neither where it was
    twice = ["// x", *CODE, *CODE]
    assert "same lines around it" in again(store, Lines(9, 9), twice).why
    # the only one, but far away and with other lines around it
    far = [*["//"] * 500, "a", "b", CODE[8], "c", "d"]
    assert "far from" in again(store, Lines(9, 9), far).why


# ---- the desk and its tools ----------------------------------------------------------------------
class Windows:
    def __init__(self):
        self.calls, self.now = [], Look()

    def show(self, exhibit, place):
        self.calls.append(("show", exhibit.number, str(place) if place else ""))

    def changed(self, number):
        self.calls.append(("changed", number))

    def look(self, number):
        return self.now

    def close(self, number):
        self.calls.append(("close", number))


@pytest.fixture
def desk(store):
    def open_node(name):
        if name != "Demo::count":
            raise ExhibitError(f"no source text for {name}")
        return ex(shades=[Shade(Lines(9, 9), "evidence", "the model's evidence")])

    d = Desk(store, open_node, lambda e: "the graph's revision")
    d.windows = Windows()
    return d


@pytest.fixture
def call(desk):
    tools = DirectTools(exhibit_tools(desk, lambda: BOT))

    def run(name, **args):
        out = tools.call(name, args)
        return out.content if out.is_error else json.loads(out.content)

    return run


def test_an_exhibit_keeps_its_number(desk):
    assert desk.show(ex()).number == 1
    assert desk.show(ex(origin=Origin("b.cpp", 1, 2))).number == 2
    assert desk.close(1) == 1 and desk.current == 2
    assert desk.show(ex()).number == 1 and desk.current == 1


def test_names_of_places_for_the_guide(desk):
    desk.show(ex())
    desk.show(ex(origin=Origin("b.cpp", 1, 2, "B")))
    e, place = desk.resolve("code:1:lines=9;text=t < 3")
    assert e.number == 1 and place == Lines(9, 9, "t < 3")
    assert desk.resolve("code:lines=9;text=t")[0].number == 2
    assert desk.title(e, Lines(9, 9)) == "line 9 of Demo::count"
    assert desk.name(1, place) == "code:1:lines=9;text=t < 3"
    with pytest.raises(ExhibitError, match="exhibit 7 is not open"):
        desk.resolve("code:7:lines=1")


def test_the_tools_show_look_read_and_shade(desk, call):
    assert "exhibit_show opens one" in call("exhibit_look")["note"]
    assert "no source text" in call("exhibit_show", node="x")
    out = call("exhibit_show", node="Demo::count", place="lines=7")
    assert out["exhibit"] == 1 and out["shaded"][0]["role"] == "evidence"
    assert desk.windows.calls == [("show", 1, "lines=7")]
    assert out["origin"] == "src/count.cpp, lines 5 to 12 at abc1234: the graph's revision"
    assert call("exhibit_read", place="lines=9-10")["text"].splitlines()[0].startswith(" 9  ")
    assert call("exhibit_read")["place"] == "lines=5-12"
    assert "17 lines" in call("exhibit_read", place="lines=400")
    shaded = call("exhibit_shade", place="lines=7", role="focus", why="starts at 0")["shaded"]
    assert shaded[1] == {"place": "lines=7", "role": "focus", "why": "starts at 0", "by": "agent"}
    assert len(call("exhibit_shade", clear=True)["shaded"]) == 1  # the record's stays
    assert call("exhibit_close") == {"closed": 1}


def test_what_the_person_sees_is_as_of_now_and_resting_only_if_shared(desk, call):
    call("exhibit_show", node="Demo::count")
    desk.windows.now = Look(Lines(5, 12), Lines(9, 9), Lines(8, 9), None, False, "person")
    seen = call("exhibit_look")["person_sees"]
    assert seen["in_view"] == "lines=5-12" and seen["clicked"] == "lines=9"
    assert seen["selected"] == "lines=8-9" and seen["view_moved_by"] == "person"
    assert "not shared" in seen["mouse_rests_on"]
    desk.windows.now = Look(Lines(5, 12), resting=Lines(7, 7), shares=True)
    assert call("exhibit_look")["person_sees"]["mouse_rests_on"] == "lines=7"


def test_an_agent_comments_as_itself_and_answers(desk, call, store):
    call("exhibit_show", node="Demo::count")
    made = call("exhibit_comment", text="t may be 3", place="lines=9", purpose="doubt")
    assert call("exhibit_comments")["comments"][0]["by_kind"] == "agent"
    assert desk.windows.calls[-1] == ("changed", 1)
    asked = desk.comment(1, Lines(7, 7), "Why 0?", ADA, "question")
    assert call("exhibit_comment", text="It counts.", answer_to=asked.id)["state"] == ANSWERED
    assert "not both" in call("exhibit_comment", text="x")
    desk.set_state(made["id"], DROPPED, ADA)
    assert [c["id"] for c in call("exhibit_comments")["comments"]] == [asked.id]
    assert len(call("exhibit_comments", state="all")["comments"]) == 2


def test_notes_say_moved_detached_and_what_is_not_shown(desk):
    store = desk.comments
    first = store.add(ex(), Lines(9, 9), "about t", ADA)
    store.add(ex(), Lines(11, 11), "by a model", BOT)
    store.set_state(store.add(ex(), Lines(5, 5), "old", ADA).id, RESOLVED, ADA)
    now = ["// new", *CODE[:8], "    changed();", *CODE[9:]]
    desk.show(ex(now))
    notes, said = desk.notes(1)
    assert [n.line for n in notes] == [0, 12] and said == "1 resolved or dropped"
    assert "DETACHED from line 9: its text is no longer" in notes[0].head
    assert "It was about: touched += t < 3" in notes[0].text and notes[0].id == first.id
    assert "Moved here from line 11" in notes[1].head
    assert [a for a, _ in notes[1].actions] == ["answer", "resolved", "dropped"]  # not edit
    assert len(desk.notes(1, every=True)[0]) == 3


def test_effects_and_names_of_the_tools(desk):
    specs = exhibit_tools(desk, lambda: BOT)
    assert {s.name: s.side_effect for s in specs} == {
        "exhibit_show": "view",
        "exhibit_look": "read",
        "exhibit_read": "read",
        "exhibit_shade": "view",
        "exhibit_comments": "read",
        "exhibit_comment": "write",
        "exhibit_close": "view",
    }
    assert not any(w in s.description.lower() for s in specs for w in ("verdict", "accept"))


def test_finding_text_ignores_case_and_takes_no_patterns():
    assert ex().find("TOUCHED") == [(7, 8, 15), (9, 8, 15), (11, 11, 18)]
    assert ex().find("t*") == [] and ex().find("") == []


def test_the_note_on_the_working_copy(repo):
    from dataclasses import replace

    root, first, second, third = repo
    files = Checkouts({"demo": root})
    assert files.working_note(files.open(replace(ORIGIN, revision=third))) == ""
    assert "DIFFERENT" in files.working_note(files.open(replace(ORIGIN, revision=first)))
    (root / "src" / "count.cpp").write_text("\n".join(["//", "//", *CODE]))  # read again each time
    assert "2 further down" in files.working_note(files.open(replace(ORIGIN, revision=first)))


def test_a_note_is_broken_for_the_room_there_is():
    note = Note(5, "x", "head", "one two three four five six seven eight nine ten")
    assert "one two three four<br/>" in code_page(ex(), notes=[note], note_width=22)
    assert "nine ten</span>" in code_page(ex(), notes=[note])


def test_lines_are_counted_as_git_counts_them(repo):
    root, *_ = repo
    (root / "src" / "odd.cpp").write_bytes(b"a\r\nb\x0cc\r\n\xe2\x80\xa8d\n")
    e = Checkouts({"demo": root}).open(Origin("src/odd.cpp", 3, 3, project="demo"))
    assert e.content == ["a", "b\x0cc", " d"] and e.code(Lines(3, 3)) == " d"


def test_a_graph_node_as_an_origin_and_by_name():
    from graphkit_core.exhibit.sources import node_named, node_origin
    from graphkit_core.model import Node
    from graphkit_core.node_text import SourceRange

    a = Node("Function:u1", "Function", "run", {"uid": "u1", "qname": "A::run"})
    b = Node("Function:u2", "Function", "run", {"uid": "u2", "qname": "B::run"})
    c = Node("c", "File", "c.cpp")
    made = node_origin(a, SourceRange("demo", "a.cpp", 3, 9, "v1"))
    assert (made.title, made.uid, made.revision, made.last) == ("A::run", "u1", "v1", 9)
    assert node_origin(c, SourceRange("demo", "c.cpp", 1, 0, "")).uid == "c"
    nodes = [a, b, c]
    assert node_named(nodes, "Function:u2") is b and node_named(nodes, "u1") is a
    assert node_named(nodes, "B::run") is b and node_named(nodes, "c.cpp") is c
    with pytest.raises(ExhibitError, match="2 nodes are called 'run'"):
        node_named(nodes, "run")
    with pytest.raises(ExhibitError, match="not in the view"):
        node_named(nodes, "elsewhere")
