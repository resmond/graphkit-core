"""What changes a repository, and the checks before it (brief, sections 2, 4, 10 and 11).

Each action waits for git, then gives ``Done`` or raises ``GitError`` with what a person is told.
Nothing here forces, discards, stashes, rebases or skips a hook.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, replace

from graphkit_core.explorer import git as g
from graphkit_core.explorer.git import Git, GitError, Refusal
from graphkit_core.explorer.read import NESTED, FileRow, Push, Status, operation_text, read_status
from graphkit_core.explorer.words import count, shown


@dataclass(frozen=True)
class Done:
    text: str
    commit: str = ""


def _status(git: Git) -> Status:
    s = read_status(git)
    if s.problem is not None:
        raise GitError(s.problem)
    if s.kind != "repository":
        raise g.refuse(g.GONE if s.kind == "gone" else g.NOT_REPO)
    return s


def _idle(s: Status) -> None:
    if s.operation:
        raise g.refuse(g.OTHER, operation_text(s))


def _do(git: Git, command: g.Command, what: str = "") -> g.Answer:
    try:
        return git.do(command)
    except GitError as exc:
        if what:
            raise GitError(g.overwriting(exc.refusal, what)) from None
        raise


# ---- staging ----------------------------------------------------------------------------------
def _pick(rows: Sequence[FileRow], paths: Sequence[str], what: str) -> list[FileRow]:
    """The rows of these paths; GitError names the ones that are not there."""
    known = {r.path: r for r in rows}
    if missing := [p for p in paths if p not in known]:
        names = ", ".join(shown(p) for p in missing[:5])
        raise g.refuse(g.OTHER, f"Not {what}: {names}", files=missing)
    if not paths:
        raise g.refuse(g.OTHER, "No file was named.")
    return [known[p] for p in dict.fromkeys(paths)]


def stage(git: Git, paths: Sequence[str]) -> Done:
    s = _status(git)
    _idle(s)
    rows = _pick(s.changes, paths, "among the files with changes to stage")
    if any(r.special == NESTED for r in rows):
        raise g.refuse(g.OTHER, "A repository inside this one is not staged from here.")
    _do(git, g.stage([p for r in rows for p in r.paths]))
    return Done(f"Staged {count(len(rows), 'file')}")


def unstage(git: Git, paths: Sequence[str]) -> Done:
    s = _status(git)
    _idle(s)
    rows = _pick(s.staged, paths, "staged")
    _do(git, g.unstage([p for r in rows for p in r.paths]))
    return Done(f"Unstaged {count(len(rows), 'file')}")


# ---- commit -----------------------------------------------------------------------------------
def commit_off(s: Status) -> str:
    """Why a commit cannot be made now; "" when it can (once there is a message)."""
    if s.operation:
        return operation_text(s)
    if s.detached:
        return "Create a branch first"
    if s.conflicts:
        return "Solve the conflicts first"
    return "" if s.staged else "Commit (nothing staged)"


def staged_key(rows: Sequence[FileRow]) -> frozenset:
    """The staged files and which version of each."""
    return frozenset((r.path, r.old_path, r.letter, r.stamp) for r in rows)


def commit(
    git: Git,
    message: str,
    shown_rows: Sequence[FileRow] | None = None,
    paths: Sequence[str] | None = None,
) -> Done:
    """Commit what is staged, if that is what was shown (the panel), or named (an agent)."""
    if not message.strip():
        raise g.refuse(g.OTHER, "The commit has no message.")
    s = _status(git)
    if shown_rows is not None and staged_key(shown_rows) != staged_key(s.staged):
        raise g.refuse(g.CHANGED)
    if paths is not None and set(paths) != {r.path for r in s.staged}:
        names = ", ".join(shown(r.path) for r in s.staged) or "nothing"
        text = f"The staged files are not the ones listed. Staged now: {names}"
        raise g.refuse(g.CHANGED, text)
    if why := commit_off(s):
        raise g.refuse(g.OTHER, "Nothing is staged." if why.startswith("Commit (") else why)
    try:
        git.do(g.commit(message))
    except GitError as exc:
        refusal = exc.refusal
        hooks = ("pre-commit", "prepare-commit-msg", "commit-msg")
        if refusal.kind == g.OTHER and "gpg failed" not in refusal.details and _hook(git, *hooks):
            raise g.refuse(g.HOOK, details=refusal.details) from None
        raise
    ident = git.said("rev-parse", "HEAD") or ""
    return Done(f"Committed {count(len(s.staged), 'file')} as {ident[:7]}", ident)


def _hook(git: Git, *names: str) -> bool:
    for name in names:
        path = git.said("rev-parse", "--git-path", f"hooks/{name}")
        if path and os.access(os.path.join(git.root, path), os.X_OK):
            return True
    return False


# ---- branches ---------------------------------------------------------------------------------
def check_branch_name(git: Git, name: str) -> None:
    """GitError unless git allows this name, as it is written."""
    answer = git.run(g.check_name(name))
    if answer.code or os.fsdecode(answer.out).removesuffix("\n") != name:
        text = f"Git does not allow the name {shown(name)}" if name else "The branch needs a name"
        raise g.refuse(g.NAME, text, answer.err)


def _exists(git: Git, name: str) -> bool:
    return git.said("show-ref", "--verify", "--hash", f"refs/heads/{name}") is not None


def switch(git: Git, name: str) -> Done:
    s = _status(git)
    _idle(s)
    check_branch_name(git, name)
    if not _exists(git, name):
        raise g.refuse(g.OTHER, f"There is no branch {shown(name)}")
    _do(git, g.switch(name), "Switching")
    return Done(f"Switched to {shown(name)}")


def create(git: Git, name: str) -> Done:
    s = _status(git)
    _idle(s)
    check_branch_name(git, name)
    if _exists(git, name):
        raise g.refuse(g.NAME, f"There is a branch {shown(name)} already")
    _do(git, g.create(name), "Switching")
    return Done(f"Created {shown(name)} and switched to it")


# ---- the remote -------------------------------------------------------------------------------
def fetch_off(s: Status) -> str:
    if not s.remotes:
        return "This repository has no remote"
    return "" if s.remote and s.remote != "." else "Set this branch's upstream first."


def pull_off(s: Status) -> str:
    if why := fetch_off(s):
        return why
    if s.operation:
        return operation_text(s)
    if s.detached:
        return "Create a branch first"
    if s.gone:
        return f"{shown(s.upstream)} is gone"
    return "" if s.upstream else "This branch has no upstream to pull from"


def _network(git: Git, command: g.Command) -> g.Answer:
    try:
        return git.do(command)
    except GitError as exc:
        refusal = exc.refusal
        if refusal.kind == g.OTHER and "Could not resolve host" in refusal.details:
            raise g.refuse(g.OTHER, "The remote was not reached.", refusal.details) from None
        raise


def fetch(git: Git) -> Done:
    s = _status(git)
    if why := fetch_off(s):
        raise g.refuse(g.OTHER, why)
    _network(git, g.fetch(s.remote))
    return Done(f"Fetched from {shown(s.remote)}")


def pull(git: Git) -> Done:
    s = _status(git)
    if why := pull_off(s):
        raise g.refuse(g.OTHER, why)
    _network(git, g.fetch(s.remote))
    s = _status(git)
    here, there = shown(s.branch), shown(s.upstream)
    if s.gone:
        raise g.refuse(g.NO_UPSTREAM, f"{there} is gone")
    if s.ahead and s.behind:
        raise g.refuse(
            g.DIVERGED,
            f"Pull stopped: {here} and {there} have both moved, so it cannot fast-forward. "
            "Nothing was changed.",
        )
    if not s.behind:
        return Done(f"Nothing new on {there}")
    _do(git, g.forward(), "Pulling")
    return Done(f"Pulled {count(s.behind, 'commit')} from {there}")


def push(git: Git, plan: Push) -> Done:
    """Exactly the commit the question showed, whatever was committed since."""
    if len(plan.commit) < 40 or not all(c in "0123456789abcdef" for c in plan.commit):
        raise ValueError("a push names a whole commit")
    answer = git.run(g.push(plan.remote, plan.commit, plan.remote_branch))
    if answer.code:
        raise GitError(_push_refusal(git, answer))
    where = f"{shown(plan.remote)}/{shown(plan.remote_branch)}"
    text = f"Pushed {count(plan.count, 'commit')} to {where}"
    if plan.new:
        text = f"Pushed {shown(plan.branch)} as {where}"
        upstream = git.run(g.set_upstream(plan.remote, plan.remote_branch, plan.branch))
        if upstream.code:
            text += ", but its upstream could not be set"
    return Done(text, plan.commit)


def _push_refusal(git: Git, answer: g.Answer) -> Refusal:
    refusal = g.sort(answer)
    if refusal.kind != g.OTHER:
        return refusal
    said = answer.out.decode("utf-8", "replace")
    details = "\n".join(x for x in (said.strip(), answer.err) if x)
    refused = [x for x in said.splitlines() if x.startswith("!")]
    if any("(fetch first)" in x or "(non-fast-forward)" in x or "(stale" in x for x in refused):
        return Refusal(g.REJECTED, g.WORDS[g.REJECTED], details)
    if refused:
        return Refusal(g.OTHER, "The remote refused the push.", details)
    if "Could not resolve host" in details:
        return Refusal(g.OTHER, "The remote was not reached.", details)
    if _hook(git, "pre-push") and "failed to push some refs" in details:
        return Refusal(g.HOOK, "The push was refused by a hook.", details)
    return replace(refusal, details=details)
