import os

import pytest

from graphkit_core.explorer import diff as d
from graphkit_core.explorer.diff import DiffRef, read_diff, ref_of
from graphkit_core.explorer.look import look_inside
from graphkit_core.explorer.read import FileRow, Reading, read_touched


def signs(shown):
    return [(r.kind, r.text) for r in shown.change.rows if r.kind in ("added", "removed")]


def test_each_list_has_its_own_difference(repo):
    repo.write(**{"a.txt": "one\n2\nthree\n"})
    repo.run("add", "a.txt")
    repo.write(**{"a.txt": "one\n2\n3\n"})
    s = repo.status()
    staged, changed = (
        read_diff(repo.git, ref_of(s.staged[0])),
        read_diff(repo.git, ref_of(s.changes[0])),
    )
    assert signs(staged) == [("removed", "two"), ("added", "2")]
    assert signs(changed) == [("removed", "three"), ("added", "3")]
    assert staged.ref.words == "staged" and changed.ref.words == "not staged"
    repo.run("add", "a.txt")
    assert read_diff(repo.git, changed.ref).note == d.SAME


def test_a_new_file_is_all_added(repo):
    repo.write(**{"n.txt": "x\ny", "empty.txt": ""})
    rows = {r.path: r for r in repo.status().changes}
    shown = read_diff(repo.git, ref_of(rows["n.txt"]))
    assert shown.ref.kind == "new file" and signs(shown) == [("added", "x"), ("added", "y")]
    assert shown.change.rows[-1].kind == "note"
    assert read_diff(repo.git, ref_of(rows["empty.txt"])).change.files[0].added == 0


def test_a_commits_difference_also_the_first_and_a_rename(repo):
    first = repo.run("rev-parse", "HEAD")
    shown = read_diff(repo.git, ref_of(read_touched(repo.git, first)[0]))
    assert len(signs(shown)) == 3 and shown.ref.words == f"commit {first[:7]}"
    repo.run("mv", "a.txt", "b.txt")
    repo.write(**{"b.txt": "one\ntwo\nthree\nfour\n"})
    moved = repo.commit("moved")
    shown = read_diff(repo.git, ref_of(read_touched(repo.git, moved)[0]))
    assert signs(shown) == [("added", "four")] and shown.change.files[0].old_path == "a.txt"


@pytest.mark.parametrize("name", ["sp ace.txt", "new\nline", "[1].txt", "-x", "ü", "b\udcff"])
def test_odd_names_have_a_difference_with_all_their_lines(repo, name):
    repo.put(name, "1\n2\n3\n4\n5\n6\n7\n8\n9\n")
    assert len(signs(read_diff(repo.git, ref_of(repo.status().changes[0])))) == 9
    repo.commit("odd")
    repo.put(name, "1\n2\n3\n4\n5\n6\n7\n8\nnine\n")
    shown = read_diff(repo.git, ref_of(repo.status().changes[0]))
    assert signs(shown) == [("removed", "9"), ("added", "nine")]
    assert sum(r.kind == "same" for r in shown.change.rows) == 8


def test_large_and_binary_are_said(repo, monkeypatch):
    repo.put("b.bin", b"\0" * 340_000)
    repo.put("large.txt", b"x\n" * 1_100_000)
    rows = {r.path: r for r in repo.status().changes}
    assert read_diff(repo.git, ref_of(rows["b.bin"])).note == d.BINARY
    assert read_diff(repo.git, ref_of(rows["large.txt"])).note == d.TOO_LARGE
    assert look_inside(repo.git, rows["b.bin"]).note == "Binary file, 340 KB"
    repo.commit("both", {"a.txt": "y\n" * 100})
    monkeypatch.setattr(d, "MAX_BYTES", 50)
    repo.write(**{"a.txt": "z\n" * 100})
    assert read_diff(repo.git, ref_of(repo.status().changes[0])).note == d.TOO_LARGE


def test_a_link_is_its_target_not_the_file_it_leads_to(repo, tmp_path):
    (tmp_path / "outside").write_text("secret\n")
    os.symlink(tmp_path / "outside", repo.root / "link")
    row = repo.status().changes[0]
    assert signs(read_diff(repo.git, ref_of(row))) == [("added", str(tmp_path / "outside"))]
    assert "secret" not in look_inside(repo.git, row).html


def test_line_ends_of_another_system(repo):
    repo.run("config", "core.autocrlf", "true")
    repo.put("a.txt", b"one\r\n2\r\nthree\r\n")
    assert signs(read_diff(repo.git, ref_of(repo.status().changes[0]))) == [
        ("removed", "two"), ("added", "2"),
    ]  # fmt: skip


def test_a_stamp_changes_with_the_file(repo):
    repo.write(**{"a.txt": "1\n"})
    ref = DiffRef(repo.path, "a.txt", d.NOT_STAGED)
    one = d.stamp(ref, Reading(repo.status()))
    repo.write(**{"a.txt": "22\n"})
    two = d.stamp(ref, Reading(repo.status()))
    assert one != two and two is not None
    repo.run("checkout", "a.txt")
    assert d.stamp(ref, Reading(repo.status())) is None


def test_look_inside(repo):
    repo.write(**{"long.py": "x = 1  # <b>\n" * 500})
    look = look_inside(repo.git, FileRow(repo.path, "long.py", letter="U"))
    assert look.lines == 400 and "&lt;b&gt;" in look.html and "color:" in look.html
    assert look.note == "The first 400 lines."
    os.unlink(repo.root / "a.txt")
    look = look_inside(repo.git, repo.status().changes[0])
    assert "three" in look.html and look.detail == "deleted"  # its last committed text
    head = repo.run("rev-parse", "HEAD")
    assert "one" in look_inside(repo.git, FileRow(repo.path, "a.txt", head, "A")).html
    assert look_inside(repo.git, FileRow(repo.path, "none")).note
    gone = repo.commit("gone")
    assert "two" in look_inside(repo.git, read_touched(repo.git, gone)[0]).html


def test_the_page_is_the_reviews_without_its_box(repo):
    repo.write(**{"a.txt": "one\n2\nthree\n", "n.txt": "x\n" * 5000})
    rows = {r.path: r for r in repo.status().changes}
    page = d.page_of(d.exhibit_of(read_diff(repo.git, ref_of(rows["a.txt"]))), True, "standard")
    assert "Viewed" not in page and "ev:line:" in page
    long = d.exhibit_of(read_diff(repo.git, ref_of(rows["n.txt"])))
    page = d.page_of(long, True, "standard")
    assert page.count("ev:line:") == d.MAX_SHOWN and "All 3000 lines" in page
