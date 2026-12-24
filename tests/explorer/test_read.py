import os
import subprocess
import time

import pytest

from graphkit_core.explorer import git as g
from graphkit_core.explorer import tree as t
from graphkit_core.explorer.git import Git, GitError, Stopper, environment
from graphkit_core.explorer.read import (
    BRANCHES,
    FILES,
    FOLDER,
    GONE,
    NESTED,
    RECENT,
    REPO,
    SUBMODULE,
    Want,
    read_branches,
    read_commits,
    read_files,
    read_push,
    read_root,
    read_status,
    read_touched,
)
from graphkit_core.explorer.words import ago, shown

ODD = ["with space.txt", "new\nline.txt", "[1].txt", "-lead.txt", "ü.txt", "b\udcff.txt"]


def rows(some):
    return [(r.letter, r.path) for r in some]


# ---- status -----------------------------------------------------------------------------------
def test_staged_and_changed_again_is_in_both_lists_and_counts_once(repo):
    repo.write(**{"a.txt": "1\n", "new.txt": "n\n"})
    repo.run("add", "a.txt")
    repo.write(**{"a.txt": "2\n"})
    s = repo.status()
    assert rows(s.staged) == [("M", "a.txt")]
    assert rows(s.changes) == [("M", "a.txt"), ("U", "new.txt")]
    assert s.changed == 2 and s.branch == "main" and s.kind == REPO


def test_renamed_deleted_and_retyped(repo):
    repo.commit(files={"gone.txt": "g\n", "type.txt": "t\n"})
    repo.run("mv", "a.txt", "b.txt")
    os.unlink(repo.root / "gone.txt")
    os.unlink(repo.root / "type.txt")
    os.symlink("b.txt", repo.root / "type.txt")
    s = repo.status()
    assert rows(s.staged) == [("R", "b.txt")] and s.staged[0].old_path == "a.txt"
    assert s.staged[0].paths == ("a.txt", "b.txt")
    assert rows(s.changes) == [("D", "gone.txt"), ("M", "type.txt")]


def test_names_that_are_hard_to_say(repo):
    for name in ODD:
        repo.put(name, "x\n")
    s = repo.status()
    assert sorted(r.path for r in s.changes) == sorted(ODD)
    assert shown("b\udcff.txt") == "b\ufffd.txt" and shown("new\nline.txt") == "new\ufffdline.txt"
    assert set(ODD) < set(read_files(repo.git).paths)


def test_ahead_and_behind(repo, remote, other):
    other.commit("theirs")
    other.run("push", "-q")
    repo.commit("mine")
    repo.run("fetch", "-q")
    s = repo.status()
    assert (s.ahead, s.behind, s.upstream, s.remote, s.remote_branch) == (
        1, 1, "origin/main", "origin", "main",
    )  # fmt: skip
    assert s.fetched is not None and time.time() - s.fetched < 60


def test_what_a_root_can_be(tmp_path, repo):
    (tmp_path / "plain").mkdir()
    (repo.root / "sub").mkdir()
    assert read_status(Git(str(tmp_path / "plain"))).kind == FOLDER
    assert read_status(Git(str(tmp_path / "none"))).kind == GONE
    assert read_status(Git(os.path.join(repo.path, "sub"))).kind == FOLDER  # not the repository
    s = read_status(Git(repo.path, program="no-such-git"))
    assert s.kind == FOLDER and s.no_git


def test_before_the_first_commit(make):
    r = make("empty")
    r.write(**{"a.txt": "a"})
    s = r.status()
    assert s.head == "" and s.branch == "main" and s.changed == 1 and s.last is None
    assert read_commits(r.git, s) == ()


def test_detached(repo):
    repo.run("switch", "-q", "--detach")
    s = repo.status()
    assert s.detached and s.head == repo.run("rev-parse", "HEAD")


def test_an_upstream_that_is_gone(repo, remote):
    repo.commit("more")
    repo.run("update-ref", "-d", "refs/remotes/origin/main")
    s = repo.status()
    assert s.gone and s.upstream == "origin/main" and (s.ahead, s.behind) == (0, 0)


def test_conflicts_and_the_operation(repo):
    repo.run("switch", "-qc", "side")
    repo.commit("side", {"a.txt": "side\n"})
    repo.run("switch", "-q", "main")
    repo.commit("main", {"a.txt": "main\n"})
    repo.raw("merge", "side", check=False)
    s = repo.status()
    assert s.operation == "merge" and rows(s.conflicts) == [("!", "a.txt")]
    assert not s.staged and not s.changes
    repo.run("merge", "--abort")
    repo.raw("rebase", "side", check=False)
    assert repo.status().operation == "rebase"
    repo.run("rebase", "--abort")
    repo.raw("cherry-pick", "side", check=False)
    assert repo.status().operation == "cherry-pick"
    repo.run("cherry-pick", "--abort")
    repo.raw("revert", "--no-edit", "HEAD~1", check=False)
    assert repo.status().operation == "revert"


def test_a_submodule_and_a_repository_inside_are_one_row(repo, make):
    lib = make("lib")
    lib.commit("lib", {"x.txt": "x"})
    allow = ("-c", "protocol.file.allow=always")
    repo.run(*allow, "submodule", "--quiet", "add", str(lib.root), "lib")
    repo.commit("with lib")
    (repo.root / "lib" / "x.txt").write_text("changed")
    inner = make("repo/inner")
    inner.commit("i", {"y.txt": "y"})
    s = repo.status()
    assert [(r.path, r.letter, r.special) for r in s.changes] == [
        ("lib", "M", SUBMODULE), ("inner", "U", NESTED),
    ]  # fmt: skip
    assert read_files(repo.git).submodules == {"lib", "inner"}


# ---- branches and commits ---------------------------------------------------------------------
def test_branches_the_current_one_first(repo, remote, tmp_path):
    repo.run("branch", "old")
    repo.commit("newer")
    repo.run("branch", "newer")
    repo.run("worktree", "add", "-q", str(tmp_path / "tree"), "old")
    some = read_branches(repo.git)
    assert [b.name for b in some] == ["main", "newer", "old"]
    main, newer, old = some
    assert main.current and (main.upstream, main.ahead) == ("origin/main", 1)
    assert newer.upstream == "" and old.worktree == os.path.realpath(tmp_path / "tree")
    assert not main.worktree


def test_commits_say_whether_they_are_pushed(repo, remote):
    repo.commit("mine")
    s = repo.status()
    some = read_commits(repo.git, s)
    assert [(c.subject, c.pushed) for c in some] == [("mine", False), ("first", True)]
    repo.run("switch", "-qc", "topic")
    repo.commit("on topic")
    some = read_commits(repo.git, repo.status())
    assert [c.pushed for c in some] == [False, False, True] and repo.status().unpushed == 2
    repo.run("remote", "remove", "origin")
    assert read_commits(repo.git, repo.status())[0].pushed is None


def test_what_a_commit_changed(repo):
    first = repo.run("rev-parse", "HEAD")
    assert rows(read_touched(repo.git, first)) == [("A", "a.txt")]  # compared with nothing
    repo.run("switch", "-qc", "side")
    repo.commit("side", {"s.txt": "s\n"})
    repo.run("switch", "-q", "main")
    repo.run("mv", "a.txt", "b.txt")
    moved = repo.commit("moved")
    row = read_touched(repo.git, moved)[0]
    assert (row.letter, row.path, row.old_path, row.revision) == ("R", "b.txt", "a.txt", moved)
    repo.run("merge", "-q", "--no-edit", "side")
    merge = repo.run("rev-parse", "HEAD")
    assert rows(read_touched(repo.git, merge)) == [("A", "s.txt")]  # with its first parent


def test_the_push_question(repo, remote):
    with pytest.raises(GitError, match="Nothing to push"):
        read_push(repo.git)
    for n in range(23):
        repo.commit(f"c{n}")
    p = read_push(repo.git)
    assert (p.count, len(p.commits), p.new) == (23, 20, False)
    assert p.commit == p.commits[0].id == repo.run("rev-parse", "HEAD")
    repo.run("switch", "-qc", "explorer")
    p = read_push(repo.git)
    assert p.new and (p.remote, p.remote_branch, p.count) == ("origin", "explorer", 23)


def test_several_remotes_and_none_is_origin(repo, tmp_path):
    repo.run("remote", "add", "one", str(tmp_path))
    assert repo.status().remote == "one"
    repo.run("remote", "add", "two", str(tmp_path))
    with pytest.raises(GitError, match="Set this branch's upstream first"):
        read_push(repo.git)


def test_a_branch_that_follows_a_local_one_is_not_pushed_into_it(repo, remote):
    repo.run("switch", "-q", "-c", "topic", "--track", "main")
    repo.commit("t")
    with pytest.raises(GitError, match="a branch in this repository"):
        read_push(repo.git)


# ---- files ------------------------------------------------------------------------------------
def test_ignored_files_are_not_listed(repo):
    repo.write(**{".gitignore": "*.log\n", "x.log": "x", "new.txt": "n"})
    assert set(read_files(repo.git).paths) == {".gitignore", "a.txt", "new.txt"}


def test_a_tree_folds_chains_and_counts():
    paths = [
        "src/pkg/widgets/b.py",
        "src/pkg/widgets/A.py",
        "docs/x.md",
        "docs/deep/y.md",
        "z",
        "B",
    ]
    top = t.build(paths, {"src/pkg/widgets/b.py"})
    out = t.rows(top, {"src/pkg/widgets"}, {})
    assert [(r.kind, r.label, r.depth, r.count, r.changed) for r in out] == [
        ("folder", "docs", 0, 2, 0),
        ("folder", "src/pkg/widgets", 0, 2, 1),
        ("file", "A.py", 1, None, 0),
        ("file", "b.py", 1, None, 0),
        ("file", "B", 0, None, 0),
        ("file", "z", 0, None, 0),
    ]


def test_a_folder_shows_200_rows_then_more():
    top = t.build([f"f{n:04}" for n in range(450)] + ["d/x"])
    out = t.rows(top, set(), {})
    assert len(out) == 201 and out[-1].kind == "more" and out[-1].hidden == 251
    out = t.rows(top, set(), {"": 400})
    assert len(out) == 401 and out[-1].hidden == 51


def test_a_plain_folder_is_read_a_level_at_a_time(tmp_path):
    root = tmp_path / "plain"
    (root / "a" / "b").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "a" / "b" / "f.txt").write_text("f")
    (root / "loop").symlink_to(root)
    out = t.rows(t.levels(str(root), {"a"}), {"a"}, {})
    assert [(r.kind, r.path) for r in out] == [("folder", "a"), ("folder", "a/b"), ("file", "loop")]
    assert t.walk(str(root)) == (["loop", "a/b/f.txt"], False)
    assert t.walk(str(root), entries=1)[1] is True


def test_find_by_name():
    paths = ["src/card.py", "tests/test_card.py", "src/Cards/x.py", "card", "docs/b.md"]
    found, n = t.find(paths, "CARD")
    assert [f.path for f in found] == [
        "card",
        "src/card.py",
        "tests/test_card.py",
        "src/Cards/x.py",
    ]
    assert n == 4 and found[2].name_mark == (5, 9) and found[3].folder_mark == (4, 8)
    assert t.find(paths, " ") == ([], 0)
    assert t.find(paths, "src/card.py")[0][0].name_mark == (0, 7)
    assert len(t.find([f"a{n}" for n in range(150)], "a")[0]) == 100


# ---- a card's reading -------------------------------------------------------------------------
def test_only_the_open_parts_are_read(repo):
    r = read_root(repo.git, Want(repo.path))
    assert r.branches is r.commits is r.files is None
    repo.commit(files={"d/x.py": "x"})
    head = repo.run("rev-parse", "HEAD")
    want = Want(repo.path, frozenset({FILES, BRANCHES, RECENT}), commit=frozenset({head, "f" * 40}))
    r = read_root(repo.git, want)
    assert [b.name for b in r.branches] == ["main"] and len(r.commits) == 2
    assert list(r.touched) == [head] and set(r.times) == {"a.txt"}
    again = read_root(repo.git, want, r)
    assert again.tree is r.tree  # nothing changed, nothing built


# ---- running git ------------------------------------------------------------------------------
def test_the_environment_asks_for_no_password_and_names_no_repository():
    env = environment(
        {"GIT_DIR": "/x", "GIT_INDEX_FILE": "/y", "GIT_WORK_TREE": "/z", "A": "1"}, False
    )
    assert not {"GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"} & set(env) and env["A"] == "1"
    assert env["GIT_SSH_COMMAND"] == "ssh -o BatchMode=yes" and env["GIT_TERMINAL_PROMPT"] == "0"
    assert "GIT_SSH_COMMAND" not in environment({}, True)
    assert environment({"GIT_SSH_COMMAND": "mine"}, False)["GIT_SSH_COMMAND"] == "mine"


def test_a_repository_in_the_environment_changes_nothing(repo, make, monkeypatch):
    monkeypatch.setenv("GIT_DIR", str(make("elsewhere").root / ".git"))
    assert repo.status().head


def test_a_slow_read_is_stopped(tmp_path, repo, monkeypatch):
    slow = tmp_path / "slow"
    slow.write_text("#!/bin/sh\nsleep 20\n")
    slow.chmod(0o755)
    monkeypatch.setitem(g.LIMITS, g.READ, 0.2)
    began = time.monotonic()
    with pytest.raises(GitError) as e:
        Git(repo.path, program=str(slow)).run(g.status())
    assert e.value.refusal.kind == g.TIMEOUT and time.monotonic() - began < 5


def test_closing_ends_reads_only(tmp_path, repo):
    slow = tmp_path / "slow"
    slow.write_text("#!/bin/sh\nsleep 20\n")
    slow.chmod(0o755)
    stopper = Stopper()
    stopper.stop()
    with pytest.raises(GitError) as e:
        Git(repo.path, stopper, str(slow)).run(g.status())
    assert e.value.refusal.kind == g.STOPPED
    Git(repo.path, stopper).run(g.stage(["a.txt"]))  # a write goes on


def test_an_owner_git_does_not_trust():
    said = "fatal: detected dubious ownership in repository at '/x'\nTo add an exception ..."
    r = g.sort(g.Answer(128, b"", said))
    assert r.kind == g.OWNER and r.details == said


def test_a_damaged_repository_says_so(repo):
    (repo.root / ".git" / "index").write_bytes(b"nonsense")
    s = repo.status()
    assert s.kind == REPO and s.problem is not None and s.problem.details


def test_reading_leaves_the_index_alone(repo):
    index = repo.root / ".git" / "index"
    before = index.stat().st_mtime_ns
    os.utime(repo.root / "a.txt")
    read_root(repo.git, Want(repo.path, frozenset({FILES, BRANCHES, RECENT})))
    assert index.stat().st_mtime_ns == before
    assert subprocess.run(
        ["ls", str(repo.root / ".git" / "index.lock")], capture_output=True
    ).returncode


def test_words_for_time():
    now = time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1))
    assert [ago(now - s, now) for s in (5, 240, 7200, 30 * 3600, 3 * 86400, 21 * 86400)] == [
        "just now", "4 min ago", "2 h ago", "yesterday", "3 days ago", "3 weeks ago",
    ]  # fmt: skip
    assert ago(None, now) == ""
