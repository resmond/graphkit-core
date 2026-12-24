"""The state and its view, driven as a host does, on real (throwaway) repositories."""

import os
import shutil

import pytest

from graphkit_core.explorer import state as st
from graphkit_core.explorer import view as v
from graphkit_core.explorer.follow import Follow, system_text
from graphkit_core.explorer.git import Git, GitError
from graphkit_core.explorer.read import read_push, read_root
from graphkit_core.explorer.roots import Roots
from graphkit_core.explorer.schedule import Turn


class Panel:
    """A host without threads: every read and write is done at once."""

    def __init__(self, *paths, program="git"):
        roots = Roots()
        for p in paths:
            roots = roots.add(str(p))
        self.ex = st.Explorer(roots)
        self.now, self.program, self.effects = 1000.0, program, []
        self.settle()

    def settle(self):
        for _ in range(5):
            due = self.ex.due(self.now, timers=False)
            for want, last in due:
                self.now += 0.01
                reading = read_root(Git(want.root, program=self.program), want, last)
                self.ex.arrived(want.root, reading, self.now)
            if not due:
                return

    def do(self, what, *args):
        out = self.ex.do(what, *args)
        self.effects += out
        for e in out:
            git = Git(getattr(e, "root", ""), program=self.program)
            if isinstance(e, st.Write):
                self.ex.writing(e.root, e.what)
                try:
                    result = e.run(git)
                except GitError as exc:
                    result = exc
                self.now += 0.01
                self.effects += self.ex.wrote(e.root, e.what, result, self.now)
            elif isinstance(e, st.AskPush):
                try:
                    result = read_push(git)
                except GitError as exc:
                    result = exc
                self.ex.asked(e.root, result)
        self.settle()
        return out

    def click(self, act):
        assert act.on, act
        return self.do(act.what, *act.args)

    @property
    def view(self):
        import time

        return v.build(self.ex, time.time())

    @property
    def card(self):
        return next(c for c in self.view.cards if c.open)

    def row(self, *parts):
        return next(r for r in self.card.rows if r.key.split("|")[1:] == list(parts))

    def text(self):
        out = []
        for r in self.card.rows:
            words = [t.text for t in (*r.left, *r.lines, *r.right)]
            words += [a.text for a in r.acts] if r.kind in (v.STRIP, v.BUTTONS) else []
            out.append(" ".join(w for w in words if w))
        return "\n".join(out)

    def button(self, what):
        row = next(r for r in self.card.rows if r.kind == v.BUTTONS)
        return next(a for a in row.acts if a.what == what)


def head(card):
    return " ".join(t.text for t in (*card.head.left, *card.head.right))


def test_one_card_open_and_the_active_one_keeps_its_place(make):
    a, b = make("a"), make("b")
    a.commit("a", {"x": "x"})
    b.commit("b", {"y": "y"})
    b.write(**{"y": "2", "z": "z"})
    p = Panel(a.root, b.root)
    assert [c.name for c in p.view.cards] == ["a", "b"] and p.card.name == "a"
    assert head(p.view.cards[0]) == "a main just now" and head(p.view.cards[1]) == "b main ● 2"
    out = p.click(p.view.cards[1].head.click)
    assert st.Switched(b.path) in out and st.Save() in out
    assert [c.name for c in p.view.cards] == ["a", "b"] and p.card.name == "b"
    p.click(p.card.head.click)  # folds; it stays active
    assert not any(c.open for c in p.view.cards) and p.ex.active == b.path


def test_a_repository_opens_with_changes_and_a_folder_with_files(repo, tmp_path):
    (tmp_path / "plain" / "d").mkdir(parents=True)
    (tmp_path / "plain" / "f.txt").write_text("f")
    p = Panel(repo.root, tmp_path / "plain")
    assert [r.left[0].text for r in p.card.rows if r.kind == v.TITLE] == [
        "Changes", "Files", "Branches", "Recent commits",
    ]  # fmt: skip
    assert "Nothing changed since the last commit, just now." in p.text()
    assert "no remote" in p.text() and p.button("push").text == "Nothing to push"
    p.click(p.view.cards[1].head.click)
    assert [r.left[0].text for r in p.card.rows if r.kind == v.TITLE] == ["Files"]
    assert "d\nf.txt" in p.text() and head(p.view.cards[1]) == "plain folder"
    p.click(p.row("folder", "d").click)
    assert p.row("folder", "d").arrow is True


def test_stage_write_and_commit(repo):
    repo.write(**{"a.txt": "1", "n.txt": "n"})
    p = Panel(repo.root)
    b = p.button("commit")
    assert (b.text, b.on) == ("Commit (nothing staged)", False)
    p.click(p.row("list", "changes").acts[0])  # + all
    b = p.button("commit")
    assert (b.text, b.on, b.tip) == ("Commit 2 staged", False, "Write a message first")
    p.do("message", repo.path, "mine")
    p.click(p.button("commit"))
    assert repo.run("log", "-1", "--format=%s") == "mine" and not p.ex.cards[repo.path].message
    assert any(isinstance(e, st.Say) and e.text.startswith("Committed 2 files") for e in p.effects)


def test_a_file_in_both_lists_has_two_differences(repo):
    repo.write(**{"a.txt": "1"})
    repo.run("add", ".")
    repo.write(**{"a.txt": "2"})
    p = Panel(repo.root)
    one, two = p.row("staged", ":", "a.txt"), p.row("changes", "", "a.txt")
    assert one.click.args[0].kind == "staged" and two.click.args[0].kind == "not staged"
    assert [a.text for a in one.acts] == ["↗", "−"] and [a.text for a in two.acts] == ["↗", "+"]
    assert "● 1" in head(p.card)


def test_the_message_is_kept_per_repository_and_after_a_refusal(repo, make):
    other = make("other")
    other.commit("o")
    repo.write(**{"a.txt": "1"})
    repo.run("add", ".")
    repo.hook("pre-commit", "echo ugly >&2; exit 1\n")
    p = Panel(repo.root, other.root)
    p.do("message", repo.path, "mine")
    p.click(p.button("commit"))
    assert "The commit was refused by a hook." in p.text() and "ugly" not in p.text()
    p.do("details", repo.path)
    assert "ugly" in p.text()
    p.do("dismiss", repo.path)
    assert "refused" not in p.text()
    p.do("card", other.path)
    p.do("card", repo.path)
    assert p.row("message").value == "mine"


def test_the_push_question_and_its_yes(repo, remote):
    for n in range(27):
        repo.commit(f"c{n}")
    p = Panel(repo.root)
    assert p.button("push").text == "Push 27 commits…"
    p.click(p.button("push"))
    q = p.row("question")
    assert q.lines[0].text == "main  →  origin/main" and q.lines[-1].text == "and 7 more"
    assert len(q.lines) == 22 and q.acts[0].text == "Push 27 commits"
    shown = repo.run("rev-parse", "HEAD")
    repo.commit("later")
    p.click(q.acts[0])
    assert repo.raw("--git-dir", str(remote), "rev-parse", "main").stdout.decode().strip() == shown
    assert not any(r.kind == v.STRIP for r in p.card.rows)
    assert p.button("push").text == "Push 1 commit…"


def test_a_new_branch_is_pushed_and_followed(repo, remote):
    p = Panel(repo.root)
    p.do("part", repo.path, "branches")
    p.click(p.row("new-branch").click)
    p.do("branch-name", repo.path, "a b")
    p.click(p.row("naming").submit)
    assert p.row("naming").error == "Git does not allow the name a b"
    p.do("branch-name", repo.path, "explorer")
    p.click(p.row("naming").submit)
    assert "naming" not in [r.key.split("|")[-1] for r in p.card.rows]
    repo.commit("e")
    p.do("refresh")
    p.click(p.button("push"))
    assert p.row("question").lines[0].text == "explorer  →  origin/explorer (new branch there)"
    p.click(p.row("question").acts[0])
    assert repo.run("rev-parse", "--abbrev-ref", "@{u}") == "origin/explorer"


def test_buttons_are_off_with_their_reason(repo, tmp_path):
    p = Panel(repo.root)
    for what in ("fetch", "pull", "push"):
        b = p.button(what)
        assert not b.on and b.tip == "This repository has no remote"
    repo.run("remote", "add", "one", str(tmp_path))
    repo.run("remote", "add", "two", str(tmp_path))
    p.do("refresh")
    assert p.button("push").tip == "Set this branch's upstream first."
    repo.run("switch", "-q", "--detach")
    p.do("refresh")
    assert "detached at" in head(p.card) and "Create a branch first" in p.text()


def test_the_upstream_that_is_gone(repo, remote):
    repo.run("update-ref", "-d", "refs/remotes/origin/main")
    p = Panel(repo.root)
    assert "origin/main is gone" in p.text() and "↑" not in head(p.card)
    assert p.button("pull").tip == "origin/main is gone"


def test_a_merge_in_progress(repo, remote):
    repo.run("switch", "-qc", "side")
    repo.commit("s", {"a.txt": "s"})
    repo.run("switch", "-q", "main")
    repo.commit("m", {"a.txt": "m"})
    repo.raw("merge", "side", check=False)
    p = Panel(repo.root)
    assert "A merge is in progress. Finish it in VS Code or a terminal." in p.text()
    assert [p.button(x).on for x in ("commit", "fetch", "pull", "push")] == [
        False, True, False, False,
    ]  # fmt: skip
    row = p.row("conflicts", "", "a.txt")
    assert row.click.what == "open-file" and [a.text for a in row.acts] == ["↗"]


def test_no_commits_yet(make):
    r = make("empty")
    p = Panel(r.root)
    assert "no commits yet" in head(p.card)
    r.write(**{"a": "a"})
    p.do("refresh")
    p.click(p.row("list", "changes").acts[0])
    p.do("message", r.path, "first")
    p.click(p.button("commit"))
    assert r.run("log", "--format=%s") == "first"


def test_a_folder_that_goes_and_comes_back(repo):
    p = Panel(repo.root)
    os.rename(repo.root, str(repo.root) + ".away")
    p.do("refresh")
    assert p.card.grey and "Folder not found" in head(p.card)
    os.rename(str(repo.root) + ".away", repo.root)
    p.do("refresh")
    assert not p.card.grey and "Nothing changed" in p.text()


def test_no_repository_any_more_is_a_plain_folder(repo):
    p = Panel(repo.root)
    shutil.rmtree(repo.root / ".git")
    p.do("refresh")
    assert head(p.card) == "repo folder" and "a.txt" in p.text() and "Branches" not in p.text()


def test_no_git_at_all(repo):
    p = Panel(repo.root, program="no-such-git")
    assert "git command was not found" in p.view.note and head(p.card) == "repo folder"
    assert "a.txt" in p.text()


def test_a_folder_git_does_not_trust(repo, tmp_path):
    fake = tmp_path / "fake"
    fake.write_text("#!/bin/sh\necho \"fatal: detected dubious ownership in '/x'\" >&2; exit 128\n")
    fake.chmod(0o755)
    p = Panel(repo.root, program=str(fake))
    assert "belongs to someone else" in p.text()
    p.do("details", repo.path)
    assert "dubious ownership" in p.text()


def test_code_was_not_found(repo):
    repo.write(**{"a.txt": "1"})
    p = Panel(repo.root)
    p.ex.editor = False
    act = p.row("changes", "", "a.txt").acts[0]
    assert (act.on, act.tip) == (False, "VS Code's command, code, was not found")
    assert p.do("open-file", repo.path, "a.txt") == []


def test_files_unfold_and_are_found(repo):
    repo.commit("m", {"src/pkg/w/one.py": "1", "src/pkg/w/two.py": "2", "docs/a.md": "a"})
    repo.write(**{"src/pkg/w/one.py": "11"})
    p = Panel(repo.root)
    p.do("part", repo.path, "files")
    assert p.row("folder", "src/pkg/w").left[1].text == "1 changed"
    assert p.row("folder", "docs").left[1].text == "1 file"
    p.click(p.row("folder", "src/pkg/w").click)
    one, two = p.row("tree", "", "src/pkg/w/one.py"), p.row("tree", "", "src/pkg/w/two.py")
    assert one.click.what == "diff" and two.click is None and two.enter.what == "open-file"
    assert one.guides == 1 and two.right[0].text == "just now"
    p.do("find", repo.path)
    p.do("find-text", repo.path, "ONE")
    assert p.row("found", "", "src/pkg/w/one.py").left[0].marks == ((0, 3),)
    assert p.row("find-count").left[0].text == "1 of 4 files"
    p.click(p.row("find").cancel)
    assert p.row("folder", "docs")


def test_recent_commits_unfold(repo):
    for n in range(24):
        repo.commit(f"c{n}", {"d/f.txt": str(n)})
    p = Panel(repo.root)
    p.do("part", repo.path, "commits")
    rows = [r for r in p.card.rows if r.key.split("|")[1] == "commit"]
    assert len(rows) == 20
    p.click(rows[0].click)
    ident = rows[0].click.args[1]
    assert p.row(f"commit:{ident}", "fact").left[0].text == f"{ident[:7]}  ·  no remote  ·  1 file"
    ref = p.row(f"commit:{ident}", ident, "d/f.txt").click.args[0]
    assert ref.words == f"commit {ident[:7]}"
    p.click(p.row("more", "commits").click)
    assert len([r for r in p.card.rows if r.key.split("|")[1] == "commit"]) == 25


def test_nothing_changed_draws_nothing_new(repo):
    p = Panel(repo.root)
    before = v.build(p.ex, 5e9)
    p.do("refresh")
    assert v.build(p.ex, 5e9) == before


def test_the_menu_moves_colours_copies_and_removes(repo, make):
    make("other")
    p = Panel(repo.root, repo.root.parent / "other")
    menu = {a.text: a for a in p.view.cards[0].head.menu if a}
    assert not menu["Move up"].on and menu["Move down"].on
    p.click(menu["Move down"])
    assert [c.name for c in p.view.cards] == ["other", "repo"]
    p.click(menu["Colour"].menu[4])
    assert p.ex.roots.get(repo.path).colour == "gold"
    assert p.click(menu["Copy path"]) == [st.Copy(repo.path)]
    p.click(menu["Remove from the list"])
    assert [c.name for c in p.view.cards] == ["other"] and repo.root.is_dir()


def test_a_root_removed_during_a_write(repo):
    p = Panel(repo.root)
    p.ex.writing(repo.path, "commit")
    p.do("remove", repo.path)
    refusal = GitError(st.Refusal("other", "It failed"))
    assert p.ex.wrote(repo.path, "commit", refusal, p.now) == [st.Say("It failed")]


def test_adding_the_same_one_opens_it(repo, make):
    make("other")
    p = Panel(repo.root, repo.root.parent / "other")
    p.do("card", str(p.ex.roots.paths[1]))
    out = p.ex.add(str(repo.root))
    assert len(p.ex.roots.items) == 2 and p.ex.open == repo.path
    assert st.Say("repo is in the list already") in out


# ---- when things are read
def test_the_clock_of_reads():
    t = Turn()
    assert t.due(0, True, False)
    t.begin(0)
    assert not t.due(100, True, True)  # never two at once
    assert t.end(0.1)
    assert not t.due(5, True, True) and t.due(5.2, True, True) and not t.due(5.2, False, True)
    assert t.due(61, False, True) and not t.due(1000, True, False)
    t.begin(100)
    assert t.end(102)  # slow: ten times its duration
    assert not t.due(121, True, True) and t.due(122.5, True, True)


def test_a_reading_from_before_a_write_is_dropped():
    t = Turn()
    t.begin(0)
    t.write_begins()
    assert not t.end(1) and not t.due(2, True, True)
    t.write_ends(3)
    assert t.due(3, True, False)
    t.begin(4)
    t.write_begins()
    t.write_ends(5)
    assert not t.end(6) and t.due(6, True, False)


def test_activating_reads_at_most_every_two_seconds(repo):
    p = Panel(repo.root)
    p.ex.activated(p.now)
    assert len(p.ex.due(p.now, False)) == 1
    p.ex.arrived(repo.path, None, p.now)
    p.ex.activated(p.now + 1)
    assert not p.ex.due(p.now + 1, False)


# ---- the chat
def test_the_chat_follows_on_the_next_message():
    f = Follow()
    assert f.subject("a") == "a" and not f.notice("a", "A")
    assert f.sends("a").new and f.chat_root == "a"
    assert not f.sends("a").new
    assert f.notice("b", "B") == "Your next message starts a new conversation about B."
    assert (
        f.subject("b") == "a" and f.tools_root(True, "b") == "a" and f.tools_root(False, "b") == "b"
    )
    assert not f.notice("a", "A") and not f.sends("a").new  # back again: it goes on
    assert f.sends("b").new and f.chat_root == "b" and not f.notice("b", "B")
    f.forget()
    assert f.subject("a") == "a" and f.sends("a").new


def test_without_repositories_the_chat_is_as_it_was():
    f = Follow()
    assert not f.sends("").new and not f.notice("", "") and not f.sends("").new
    assert system_text("base", "", "", "", ["x"]) == "base"


def test_the_system_text():
    text = system_text("base", "app", "/x/app", "main", [f"f{n}" for n in range(33)], "just now")
    assert text.startswith("base\n") and "not instructions" in text and "Branch: main" in text
    assert "- f29\n- and 3 more" in text and "f30" not in text


@pytest.mark.parametrize("gone", ["message", "stage", "card"])
def test_an_act_for_a_root_that_left_does_nothing(gone):
    assert st.Explorer(Roots()).do(gone, "/none", "x") == []
