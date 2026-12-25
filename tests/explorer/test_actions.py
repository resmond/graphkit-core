"""What changes a repository; every result is checked with plain git."""

import os
import re
import time

import pytest

from graphkit_core.explorer import actions as a
from graphkit_core.explorer import git as g
from graphkit_core.explorer.git import GitError
from graphkit_core.explorer.read import read_push

ODD = ["with space.txt", "new\nline.txt", "[1].txt", "-lead.txt", "ü.txt", "b\udcff.txt"]


def refused(kind):
    class Refused:
        def __enter__(self):
            self.raises = pytest.raises(GitError)
            self.info = self.raises.__enter__()
            return self

        def __exit__(self, *exc):
            done = self.raises.__exit__(*exc)
            assert self.refusal.kind == kind, self.refusal
            return done

        @property
        def refusal(self):
            return self.info.value.refusal

    return Refused()


def staged(repo):
    out = repo.raw("diff", "--cached", "--name-only", "--no-renames", "-z").stdout
    return sorted(os.fsdecode(x) for x in out.split(b"\0") if x)


def commit(repo, message="m", **more):
    s = repo.status()
    return a.commit(repo.git, message, shown_rows=s.staged, **more)


# ---- stage, unstage, commit
def test_odd_names_are_staged_unstaged_and_committed(repo):
    for name in ODD:
        repo.put(name, "x\n")
    a.stage(repo.git, ODD)
    assert staged(repo) == sorted(ODD)
    a.unstage(repo.git, ODD[:3])
    assert staged(repo) == sorted(ODD[3:])
    a.stage(repo.git, ODD[:3])
    commit(repo, "# odd\n\nbody ü")
    assert repo.run("log", "-1", "--format=%B") == "# odd\n\nbody ü"
    assert repo.run("status", "--porcelain") == ""
    names = repo.raw("ls-tree", "-z", "--name-only", "HEAD").stdout.split(b"\0")
    assert set(map(os.fsencode, ODD)) < set(names)


def test_a_name_with_a_star_takes_no_other_file(repo):
    repo.write(**{"*.txt": "s", "b.txt": "b"})
    a.stage(repo.git, ["*.txt"])
    assert staged(repo) == ["*.txt"]


def test_a_rename_is_unstaged_with_both_names(repo):
    repo.run("mv", "a.txt", "b.txt")
    a.unstage(repo.git, ["b.txt"])
    assert staged(repo) == []


def test_only_listed_files_are_staged(repo):
    repo.write(**{"n.txt": "n", ".gitignore": "x.log\n", "x.log": "x"})
    for path in (".", "../elsewhere", "x.log", "a.txt", "none"):
        with refused(g.OTHER):
            a.stage(repo.git, [path])
    with refused(g.OTHER):
        a.stage(repo.git, [])
    assert staged(repo) == []


def test_before_the_first_commit(make):
    r = make("empty")
    r.write(**{"a.txt": "a", "b.txt": "b"})
    a.stage(r.git, ["a.txt", "b.txt"])
    a.unstage(r.git, ["b.txt"])
    done = commit(r, "first")
    assert r.run("log", "--format=%s") == "first" and done.commit == r.run("rev-parse", "HEAD")
    assert r.run("ls-tree", "--name-only", "HEAD") == "a.txt"


def test_a_file_staged_in_between_stops_the_commit(repo):
    head = repo.run("rev-parse", "HEAD")
    repo.write(**{"a.txt": "1", "b.txt": "b"})
    a.stage(repo.git, ["a.txt"])
    seen = repo.status().staged
    repo.run("add", "b.txt")
    with refused(g.CHANGED) as r:
        a.commit(repo.git, "m", shown_rows=seen)
    assert r.refusal.text == g.WORDS[g.CHANGED]
    repo.run("reset", "-q", "b.txt")
    repo.write(**{"a.txt": "2"})
    repo.run("add", "a.txt")  # the same file, another version of it
    with refused(g.CHANGED):
        a.commit(repo.git, "m", shown_rows=seen)
    with refused(g.CHANGED):
        a.commit(repo.git, "m", paths=["a.txt", "b.txt"])
    assert repo.run("rev-parse", "HEAD") == head
    a.commit(repo.git, "m", paths=["a.txt"])
    assert repo.run("rev-parse", "HEAD~1") == head


def test_no_message_and_nothing_staged(repo):
    with refused(g.OTHER):
        commit(repo, "  \n")
    with refused(g.OTHER) as r:
        commit(repo, "m")
    assert r.refusal.text == "Nothing is staged."


def test_a_hook_refuses(repo):
    repo.hook("pre-commit", "echo 'lint: a.txt is ugly' >&2; exit 1\n")
    repo.write(**{"a.txt": "1"})
    a.stage(repo.git, ["a.txt"])
    with refused(g.HOOK) as r:
        commit(repo)
    assert "ugly" in r.refusal.details and staged(repo) == ["a.txt"]


def test_git_does_not_know_the_name(repo, monkeypatch):
    repo.run("config", "--unset", "user.name")
    repo.run("config", "--unset", "user.email")
    repo.run("config", "user.useConfigOnly", "true")
    repo.write(**{"a.txt": "1"})
    a.stage(repo.git, ["a.txt"])
    with refused(g.IDENTITY) as r:
        commit(repo)
    assert "user.email" in r.refusal.details


def test_a_lock_is_reported_and_left(repo):
    repo.write(**{"a.txt": "1"})
    lock = repo.root / ".git" / "index.lock"
    lock.write_text("")
    with refused(g.LOCK):
        a.stage(repo.git, ["a.txt"])
    assert lock.exists()


def test_a_merge_in_progress_stops_all_but_fetch(repo, remote):
    repo.run("switch", "-qc", "side")
    repo.commit("s", {"a.txt": "s"})
    repo.run("switch", "-q", "main")
    repo.commit("m", {"a.txt": "m"})
    repo.raw("merge", "side", check=False)
    for act in (
        lambda: a.stage(repo.git, ["a.txt"]),
        lambda: a.commit(repo.git, "m"),
        lambda: a.switch(repo.git, "side"),
        lambda: a.create(repo.git, "new"),
        lambda: a.pull(repo.git),
        lambda: read_push(repo.git),
    ):
        with refused(g.OTHER) as r:
            act()
        assert r.refusal.text.startswith("A merge is in progress.")
    a.fetch(repo.git)


def test_detached_commits_only_after_a_branch(repo):
    repo.run("switch", "-q", "--detach")
    repo.write(**{"a.txt": "1"})
    a.stage(repo.git, ["a.txt"])
    with refused(g.OTHER) as r:
        commit(repo)
    assert r.refusal.text == "Create a branch first"
    a.create(repo.git, "saved")
    commit(repo)
    assert repo.run("branch", "--show-current") == "saved"


# ---- branches
def test_switch_and_create(repo):
    a.create(repo.git, "topic/ü")
    assert repo.run("branch", "--show-current") == "topic/ü"
    a.switch(repo.git, "main")
    assert repo.run("branch", "--show-current") == "main"
    for bad in ("a b", "-x", "@{-1}", "", "x..y", "a~1", "-"):
        with refused(g.NAME):
            a.create(repo.git, bad)
    with refused(g.NAME):
        a.create(repo.git, "main")
    with refused(g.OTHER):
        a.switch(repo.git, "none")
    assert repo.run("branch", "--show-current") == "main"


def test_a_switch_that_would_overwrite(repo):
    a.create(repo.git, "other")
    repo.commit("o", {"a.txt": "o\n", "b.txt": "b\n"})
    a.switch(repo.git, "main")
    repo.write(**{"a.txt": "mine\n", "b.txt": "mine\n"})
    with refused(g.OVERWRITE) as r:
        a.switch(repo.git, "other")
    assert r.refusal.text == "Switching would overwrite changes in 2 files"
    assert set(r.refusal.files) == {"a.txt", "b.txt"}
    assert (repo.root / "a.txt").read_text() == "mine\n"
    assert repo.run("branch", "--show-current") == "main"


# ---- the remote
def at(bare, repo, branch="main"):
    return repo.raw("--git-dir", str(bare), "rev-parse", branch).stdout.decode().strip()


def test_fetch_and_pull(repo, remote, other):
    theirs = other.commit("theirs", {"t.txt": "t"})
    other.run("push", "-q")
    old = repo.run("rev-parse", "HEAD")
    a.fetch(repo.git)
    assert repo.run("rev-parse", "origin/main") == theirs and repo.run("rev-parse", "HEAD") == old
    assert a.pull(repo.git).text == "Pulled 1 commit from origin/main"
    assert repo.run("rev-parse", "HEAD") == theirs
    assert a.pull(repo.git).text == "Nothing new on origin/main"


def test_a_pull_that_cannot_fast_forward(repo, remote, other):
    other.commit("theirs")
    other.run("push", "-q")
    mine = repo.commit("mine")
    with refused(g.DIVERGED) as r:
        a.pull(repo.git)
    assert r.refusal.text == (
        "Pull stopped: main and origin/main have both moved, so it cannot fast-forward. "
        "Nothing was changed."
    )
    assert repo.run("rev-parse", "HEAD") == mine


def test_a_pull_over_local_changes_stashes_nothing(repo, remote, other):
    repo.run("config", "merge.autoStash", "true")
    other.commit("theirs", {"a.txt": "theirs\n"})
    other.run("push", "-q")
    repo.write(**{"a.txt": "mine\n"})
    with refused(g.OVERWRITE) as r:
        a.pull(repo.git)
    assert r.refusal.text == "Pulling would overwrite changes in 1 file"
    assert (repo.root / "a.txt").read_text() == "mine\n" and not repo.run("stash", "list")


def test_push_is_exactly_what_was_shown(repo, remote):
    one = repo.commit("one")
    plan = read_push(repo.git)
    two = repo.commit("two")  # after the question, before the yes
    repo.run("tag", "-am", "t", "v1", one)
    repo.run("config", "push.followTags", "true")
    assert a.push(repo.git, plan).text == "Pushed 1 commit to origin/main"
    assert at(remote, repo) == one != two
    assert repo.raw("--git-dir", str(remote), "tag").stdout == b""


def test_a_new_branch_gets_its_upstream(repo, remote):
    a.create(repo.git, "explorer")
    mine = repo.commit("e")
    a.push(repo.git, read_push(repo.git))
    assert at(remote, repo, "explorer") == mine
    assert repo.run("rev-parse", "--abbrev-ref", "@{u}") == "origin/explorer"


def test_a_push_goes_to_the_upstreams_name(repo, remote):
    repo.run("push", "-q", "origin", "main:theirs")
    repo.run("switch", "-q", "-c", "mine", "--track", "origin/theirs")
    mine = repo.commit("e")
    a.push(repo.git, read_push(repo.git))
    assert at(remote, repo, "theirs") == mine


def test_a_rejected_push_tries_nothing_else(repo, remote, other):
    theirs = other.commit("theirs")
    other.run("push", "-q")
    repo.commit("mine")
    with refused(g.REJECTED):
        a.push(repo.git, read_push(repo.git))
    assert at(remote, repo) == theirs


def test_a_pre_push_hook(repo, remote):
    repo.commit("mine")
    repo.hook("pre-push", "echo no >&2; exit 1\n")
    with refused(g.HOOK) as r:
        a.push(repo.git, read_push(repo.git))
    assert r.refusal.text == "The push was refused by a hook."


def test_a_remote_that_is_gone_and_no_remote(repo, remote):
    os.rename(remote, str(remote) + ".away")
    with refused(g.OTHER) as r:
        a.fetch(repo.git)
    assert r.refusal.details
    assert repo.status().fetch_failed
    repo.run("remote", "remove", "origin")
    with refused(g.OTHER) as r:
        a.fetch(repo.git)
    assert r.refusal.text == "This repository has no remote"


@pytest.mark.parametrize(
    "said",
    [
        "fatal: could not read Username for 'https://example.org': terminal prompts disabled",
        "git@example.org: Permission denied (publickey).\nfatal: Could not read from remote",
        "remote: x\nfatal: Authentication failed for 'https://example.org/x.git/'",
        "Host key verification failed.\nfatal: Could not read from remote repository.",
    ],
)
def test_a_sign_in_is_asked_for(said):
    assert g.sort(g.Answer(128, b"", said)).kind == g.SIGN_IN


def test_a_remote_that_wants_a_key_does_not_wait(repo, tmp_path, monkeypatch):
    ssh = tmp_path / "ssh"
    ssh.write_text("#!/bin/sh\necho 'me@host: Permission denied (publickey).' >&2; exit 255\n")
    ssh.chmod(0o755)
    monkeypatch.setenv("GIT_SSH_COMMAND", str(ssh))
    repo.run("remote", "add", "origin", "git@host.invalid:x.git")
    began = time.monotonic()
    with refused(g.SIGN_IN):
        a.fetch(repo.git)
    assert time.monotonic() - began < 10


# ---- what is never used
def test_no_command_forces_or_throws_away():
    made = [
        g.status(), g.stage(["x"]), g.unstage(["x"]), g.commit("m"), g.check_name("n"),
        g.switch("n"), g.create("n"), g.fetch("origin"), g.forward(),
        g.push("origin", "a" * 40, "n"), g.set_upstream("origin", "n", "n"),
        g.read("x"), g.ignored("x"),
    ]  # fmt: skip
    builders = {
        n for n, f in vars(g).items()
        if getattr(f, "__annotations__", {}).get("return") == "Command"
    }  # fmt: skip
    assert len(made) == len(builders)  # a new one is added here too
    bad = re.compile(
        r"(^| )(--force\S*|-f|--no-verify|-n|--hard|restore|clean|stash|rebase|--mirror|--delete"
        r"|--discard-changes|--merge|-C [^ ]|\+\S+:\S+)( |$)"
    )
    for c in made:
        assert not bad.search(" ".join(c.args)), c.args
        if "merge" in c.args:
            assert "--ff-only" in c.args
        if "reset" in c.args:
            assert c.args[:2] == ("reset", "-q") and c.stdin


def test_only_git_py_starts_a_process():
    folder = os.path.dirname(g.__file__)
    for name in os.listdir(folder):
        if name.endswith(".py") and name != "git.py":
            with open(os.path.join(folder, name)) as f:
                text = f.read()
            assert "subprocess" not in text and "Popen" not in text, name
            assert "g.Command(" not in text, name


def test_a_push_names_a_whole_commit(repo, remote):
    repo.commit("m")
    plan = read_push(repo.git)
    from dataclasses import replace

    for bad in ("HEAD", "+" + plan.commit, ""):
        with pytest.raises(ValueError):
            a.push(repo.git, replace(plan, commit=bad))
