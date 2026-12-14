"""A proposed change as an exhibit: git's diff as rows, places, the page, comments."""

import re

import pytest

from graphkit_core.exhibit import Author, CommentStore, ExhibitError, Lines, PlaceError
from graphkit_core.exhibit.change import (
    ADDED,
    NOTE,
    REMOVED,
    SAME,
    change_exhibit,
    changed_words,
    parse_change_place,
)
from graphkit_core.exhibit.change_desk import ChangeDesk, places_of
from graphkit_core.exhibit.change_page import blend, change_column, change_page, look

ADA = Author("Ada")
LONG = [f"int value{n} = {n};" for n in range(1, 101)]


def text(lines):
    return "\n".join(lines) + "\n"


@pytest.fixture
def plain(repo):
    """Two places changed in one long file."""
    base = repo.commit(**{"src/a.h": text(LONG)})
    new = [*LONG]
    new[9] = "int value10 = 1000;"
    new[59:60] = ["int more = 0;", "int value60 = 60;"]
    return repo.change(base, repo.commit(**{"src/a.h": text(new)}))


def kinds(change, *some):
    return [(r.kind, r.old, r.new, r.text) for r in change.rows if r.kind in some]


# ---- reading git's diff ------------------------------------------------------------------------
def test_every_line_has_its_numbers_on_both_sides(plain):
    assert plain.size == "1 file changed, +2 −1"
    assert kinds(plain, ADDED, REMOVED) == [
        (REMOVED, 10, 0, "int value10 = 10;"),
        (ADDED, 0, 10, "int value10 = 1000;"),
        (ADDED, 0, 60, "int more = 0;"),
    ]
    same = [(r.old, r.new) for r in plain.rows if r.kind == SAME]
    assert same[0] == (1, 1) and same[-1] == (100, 101) and len(same) == 99


def test_files_that_come_go_move_and_hold_no_text(repo):
    base = repo.commit(
        **{
            "gone.txt": "one\ntwo\n",
            "old name.h": text(LONG),
            "pic.bin": b"\0\1\2",
            "end.txt": "a\nb",
        }
    )
    head = repo.commit(
        **{
            "gone.txt": None,
            "old name.h": None,
            "new/näme;x.h": text([*LONG[:-1], "last"]),
            "pic.bin": b"\0\3\4",
            "end.txt": "a\nc",
            "fresh.txt": "hello\n",
            "empty.txt": "",
        }
    )
    c = repo.change(base, head)
    by = {f.path: f for f in c.files}
    assert by["gone.txt"].status == "deleted" and by["gone.txt"].removed == 2
    assert by["fresh.txt"].status == "new file" and by["fresh.txt"].added == 1
    assert by["empty.txt"].status == "new file" and by["empty.txt"].hunks == ()
    moved = by["new/näme;x.h"]
    assert (moved.status, moved.old_path, moved.added) == ("renamed", "old name.h", 1)
    assert by["pic.bin"].binary and by["pic.bin"].hunks == ()
    assert len(kinds(c, NOTE)) == 2  # both sides of end.txt have no end of line
    page = change_page(change_exhibit(c, "x", "X"))
    assert "A binary file" in page and "renamed from old name.h" in page and "deleted" in page
    for place in ("gone.txt;old=2", "fresh.txt;new=1", "new/näme;x.h;new=100", "end.txt;new=2"):
        ex = change_exhibit(c, "x", "X")
        assert ex.write(ex.parse(place)) == place


def test_a_changed_line_that_looks_like_a_heading_is_a_line(repo):
    base = repo.commit(**{"a.sql": "-- a/x\n@@ -1 +1 @@\nkeep\n"})
    head = repo.commit(**{"a.sql": "++ b/x\ndiff --git a/x b/x\nkeep\n"})
    c = repo.change(base, head)
    assert [r[3] for r in kinds(c, REMOVED)] == ["-- a/x", "@@ -1 +1 @@"]
    assert [r[3] for r in kinds(c, ADDED)] == ["++ b/x", "diff --git a/x b/x"]


def test_the_persons_own_git_settings_change_nothing(repo):
    base = repo.commit(a="1\n2\n3\n4\n5\n6\n7\n8\n9\n")
    head = repo.commit(a="1\n2\n3\n4\nfive\n6\n7\n8\n9\n")
    before = repo.change(base, head)
    for key, value in {
        "diff.noprefix": "true",
        "diff.context": "0",
        "diff.external": "false",
        "color.ui": "always",
    }.items():
        repo.git("config", key, value)
    assert repo.change(base, head) == before


def test_the_fingerprint_is_the_diffs(plain, repo):
    again = repo.change(plain.base[:10], "HEAD")
    assert again.fingerprint == plain.fingerprint and again.head == plain.head
    head = repo.commit(**{"src/a.h": text(LONG[:50])})
    assert repo.change(plain.base, head).fingerprint != plain.fingerprint


def test_what_cannot_be_read_says_why(repo):
    head = repo.commit(a="1\n")
    for base, why in (
        ("0123456789", "not in the checkout"),
        ("--help", "not in the"),
        ("", "none"),
    ):
        with pytest.raises(ExhibitError, match=why):
            repo.change(base, head)
    with pytest.raises(ExhibitError, match="nothing is changed"):
        repo.change(head, head)


@pytest.mark.parametrize(
    "old, new, words",
    [
        ("virtual ~A() = default;", "~A() override = default;", (["virtual "], ["override "])),
        ("  HEADER();", "  HEADER_WITH_OVERRIDE();", ([], ["_WITH_OVERRIDE"])),
        ("return x;", "for (a : b) {", ([], [])),
        ("f(a, b);", "f(a, c);", (["b"], ["c"])),
        ("", "new", ([], [])),
    ],
)
def test_the_words_that_changed(old, new, words):
    one, two = changed_words(old, new)
    assert ([old[a:b] for a, b in one], [new[a:b] for a, b in two]) == words


# ---- places ------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "place", ["src/a.h;new=49", "src/a.h;old=49-50", "src/a b.h;new=3;text=x;new=4", "src/a.h"]
)
def test_a_place_reads_back_as_it_was_written(place):
    assert str(parse_change_place(place)) == place


def test_a_place_has_a_side(plain):
    ex = change_exhibit(plain, "x", "X")
    assert ex.write(ex.parse("src/a.h;old=10")) == "src/a.h;old=10"
    assert ex.write(ex.parse("a.h;new=10;text=1000")) == "src/a.h;new=10;text=1000"
    assert ex.write(ex.parse("src/a.h;old=70")) == "src/a.h;new=71"  # the same line, as it is now
    assert ex.words(ex.parse("src/a.h;old=10")) == "old line 10"
    assert plain.side_rows(parse_change_place("src/a.h;new=9-10")) == [10, 12]  # not the old 10
    for place, why in {
        "src/b.h;new=1": "not a file",
        "src/a.h;new=200": "101 lines",
        "src/a.h;new=5-2": "first before last",
        "src/a.h;lines=3": "not a place",
        "src/a.h;new=3;text=zebra": "is not on line 3",
        "": "empty",
    }.items():
        with pytest.raises(PlaceError, match=why):
            ex.parse(place)


# ---- the page ------------------------------------------------------------------------------------
def rows(page):
    """Each paragraph's number and its text."""
    found = re.findall(r"<p style=\"[^\"]*-qt-user-state:(-?\d+)\">(.*?)</p>", page)
    return [(int(n), re.sub(r"<[^>]+>", "", inner)) for n, inner in found]


def test_the_page_shows_the_parts_with_signs_and_both_numbers(plain):
    ex = change_exhibit(plain, "x", "X")
    page = change_page(ex)
    shown = dict(rows(page))
    removed, added = plain.row(0, "old", 10), plain.row(0, "new", 10)
    assert shown[removed][4:].split()[:3] == ["10", "-", "int"] and "+ int value10" in shown[added]
    assert shown[added][change_column(ex) :] == "int value10 = 1000;"
    assert plain.row(0, "new", 30) not in shown  # between the parts
    assert "@@ -7,7 +7,7 @@" in page and "All 43 lines" in page
    assert page.count(f"background-color:{look(False).added[2]}") >= 2  # its changed words


def test_more_lines_come_in_between_and_the_parts_join(plain):
    ex = change_exhibit(plain, "x", "X")
    first, last = map(int, re.findall(r"ev:rows:(\d+)-(\d+)", change_page(ex))[-4])
    assert len(ex.parts) == 2
    ex = ex.with_rows(first, last)
    ways = re.findall(r"ev:rows:(\d+)-(\d+)", change_page(ex))
    for a, b in ways:
        ex = ex.with_rows(int(a), int(b))
    assert len(ex.parts) == 1 and "ev:rows" not in change_page(ex)
    assert [n for n, _ in rows(change_page(ex)) if n] == list(range(1, len(plain.rows) + 1))


def test_a_place_that_is_not_shown_comes_onto_the_page(plain):
    ex = change_exhibit(plain, "x", "X")
    place = ex.parse("src/a.h;new=35")
    assert not ex.on_page(place.first)
    assert ex.including(place).on_page(place.first)
    folded = ex.view(0, True)
    assert folded.folded and "☑ Viewed" in change_page(folded)
    assert not folded.on_page(ex.parse("src/a.h;new=10").first)
    assert folded.including(ex.parse("src/a.h;new=10")).on_page(ex.parse("src/a.h;new=10").first)


def test_nothing_in_a_file_acts_or_hides(repo):
    base = repo.commit(**{"a.txt": "x\n"})
    head = repo.commit(**{"a.txt": '<a href="ev:viewed:0">x</a><b>\n‮abc\x07\n'})
    page = change_page(change_exhibit(repo.change(base, head), "x", "X"))
    assert "&lt;a href" in page and "<b>\n" not in page
    assert page.count("ev:viewed:0") == 2 and page.count('href="ev:viewed:0"') == 1
    assert "‮" not in page and "\x07" not in page


def test_colours_are_laid_over_the_page_and_the_other_set_has_no_red_or_green():
    assert blend("#2ea04326", "#0d1117") == "#12261e"
    assert blend("#dafbe1", "#ffffff") == "#dafbe1"
    for dark in (True, False):
        standard, other = look(dark), look(dark, "colour-blind")
        assert not {*standard.added, *standard.removed} & {*other.added, *other.removed}


# ---- comments ------------------------------------------------------------------------------------
def desk_on(tmp_path, change):
    desk = ChangeDesk(CommentStore(tmp_path / "comments"))
    desk.show(change_exhibit(change, "demo", "Demo", "p"))
    return desk


def test_a_comment_goes_along_to_the_next_version_or_is_detached(tmp_path, repo, plain):
    desk = desk_on(tmp_path, plain)
    ex = desk.get()
    made = desk.comment(1, ex.parse("src/a.h;new=60"), "Why this?", ADA)
    old = desk.comment(1, ex.parse("src/a.h;old=10"), "It was better.", ADA, "doubt")
    assert (made.side, made.file, str(made.place)) == ("new", "src/a.h", "lines=60")
    assert (old.side, old.change) == ("old", "demo")
    notes = {n.text: n for n in desk.notes(1)[0]}
    assert notes["It was better."].line == plain.row(0, "old", 10)
    # two lines more above it: it goes along
    new = ["// a", "// b", *LONG]
    new[61:62] = ["int more = 0;", "int value60 = 60;"]
    desk.show(
        change_exhibit(
            repo.change(plain.base, repo.commit(**{"src/a.h": text(new)})), "demo", "D", "p"
        )
    )
    by = {p.comment.id: p.found for p in desk.placed()}
    assert desk.get().write(by[made.id].place) == "src/a.h;new=62" and by[made.id].moved
    assert desk.get().write(by[old.id].place) == "src/a.h;new=12"  # no longer removed
    assert "Moved here from line 60" in "".join(n.head for n in desk.notes(1)[0])
    # its line is gone: it says so, on its file
    head = repo.commit(**{"src/a.h": text(["// a", *LONG])})
    desk.show(change_exhibit(repo.change(plain.base, head), "demo", "D", "p"))
    detached = [n for n in desk.notes(1)[0] if n.id == made.id]
    assert "DETACHED from line 60" in detached[0].head and detached[0].line == 1
    # and when the file is not in the change at all
    head = repo.commit(**{"src/a.h": text(LONG), "b.txt": "b\n"})
    desk.show(change_exhibit(repo.change(plain.base, head), "demo", "D", "p"))
    assert "not in this change any more" in "".join(n.head for n in desk.notes(1)[0])


def test_names_of_places_for_the_guide(tmp_path, plain):
    desk = desk_on(tmp_path, plain)
    ex, place = desk.resolve("change:src/a.h;old=10")
    assert desk.name(1, place) == "change:src/a.h;old=10"
    assert desk.title(ex, place) == "old line 10 of a.h"
    assert desk.title(*desk.resolve("change:src/a.h")) == "the file a.h"
    marks = places_of(
        [("evidence", "Evidence 1", "src/a.h;new=60"), ("doubt", "Doubt 1", "no.h;new=1")], ex
    )
    assert [(m.word, m.rows) for m in marks] == [("Evidence 1", (plain.row(0, "new", 60),))]
    # the same change again keeps what was opened and viewed
    desk.exhibits[1] = ex.view(0, True)
    assert desk.show(change_exhibit(plain, "demo", "Demo", "p")).viewed == {0}
    assert isinstance(place, Lines)
