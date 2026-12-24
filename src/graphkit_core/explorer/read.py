"""What git says about one repository, as data (brief, sections 1 to 4 and 11).

Every row carries its repository, path and revision, so blame, history and comparisons can attach
to it later. Nothing here changes a repository. The calls wait for git: a host makes them on a
thread of its own.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from graphkit_core.explorer import git as g
from graphkit_core.explorer import tree as t
from graphkit_core.explorer.git import Git, GitError, Refusal

REPO, FOLDER, GONE = "repository", "folder", "gone"  # what a root is
DISK, INDEX = "", ":"  # revisions, beside a commit's id: the file on disk, the staged version
MODIFIED, ADDED, UNTRACKED, DELETED, RENAMED, CONFLICT = "M", "A", "U", "D", "R", "!"
WORD = {
    MODIFIED: "modified", ADDED: "added", UNTRACKED: "untracked", DELETED: "deleted",
    RENAMED: "renamed", CONFLICT: "conflict",
}  # fmt: skip
SUBMODULE, NESTED = "submodule", "repository inside"
COMMITS = 20  # shown at first, and each "Show more" adds
MAX_STATS = 2000  # changed files whose time is read
_LETTER = {"T": MODIFIED, "C": ADDED}


@dataclass(frozen=True)
class FileRow:
    root: str
    path: str
    revision: str = DISK
    letter: str = ""
    old_path: str = ""
    when: float | None = None
    special: str = ""  # SUBMODULE or NESTED: one row, the panel does not go into it
    stamp: tuple = field(default=(), repr=False)  # changes when the file does

    @property
    def paths(self) -> tuple[str, ...]:
        """What git is told: for a rename, both names."""
        return (self.old_path, self.path) if self.old_path else (self.path,)


@dataclass(frozen=True)
class Status:
    root: str
    kind: str = REPO
    problem: Refusal | None = None
    no_git: bool = False
    branch: str = ""  # "" when detached
    head: str = ""  # the last commit's id, "" before the first
    upstream: str = ""  # "origin/main"
    gone: bool = False  # the upstream is not there any more
    ahead: int = 0
    behind: int = 0
    remotes: tuple[str, ...] = ()
    remote: str = ""  # the one fetch and push use; "" when that is not clear
    remote_branch: str = ""  # what a push goes to
    unpushed: int = 0  # commits no remote has, also without an upstream
    operation: str = ""  # "merge", "rebase", "cherry-pick", "revert"
    fetched: float | None = None
    fetch_failed: bool = False
    last: float | None = None  # when the last commit was made
    staged: tuple[FileRow, ...] = ()
    changes: tuple[FileRow, ...] = ()
    conflicts: tuple[FileRow, ...] = ()

    @property
    def detached(self) -> bool:
        return self.kind == REPO and not self.branch and bool(self.head)

    @property
    def changed(self) -> int:
        """Files, so one that is staged and changed again counts once."""
        return len({f.path for f in (*self.staged, *self.changes, *self.conflicts)})

    @property
    def local_upstream(self) -> bool:
        return bool(self.upstream) and self.remote == "."

    def letters(self) -> dict[str, str]:
        """Each changed file's letter: the conflict, else what is not staged, else what is."""
        return {f.path: f.letter for f in (*self.staged, *self.changes, *self.conflicts)}


@dataclass(frozen=True)
class Branch:
    root: str
    name: str
    current: bool = False
    upstream: str = ""
    gone: bool = False
    ahead: int = 0
    behind: int = 0
    when: float | None = None
    worktree: str = ""  # open in this other folder


@dataclass(frozen=True)
class Commit:
    root: str
    id: str
    subject: str
    author: str
    when: float
    parents: tuple[str, ...] = ()
    pushed: bool | None = None  # None: there is no remote


@dataclass(frozen=True)
class Push:
    """What the push question shows, and exactly what a yes does."""

    root: str
    branch: str
    remote: str
    remote_branch: str
    commit: str
    new: bool  # the branch is not on the remote yet
    commits: tuple[Commit, ...] = ()  # the newest ones
    count: int = 0


# ---- what a root is ---------------------------------------------------------------------------
def top_of(git: Git) -> str | None:
    """The repository's top folder; None when the folder is in none."""
    answer = git.run(g.read("rev-parse", "--show-toplevel"))
    if answer.code:
        refusal = g.sort(answer)
        if refusal.kind == g.NOT_REPO:
            return None
        raise GitError(refusal)
    return os.fsdecode(answer.out).removesuffix("\n")


def _folders(git: Git) -> tuple[str, str]:
    """git's own folder for this checkout, and the one its worktrees share."""
    own = git.said("rev-parse", "--absolute-git-dir") or ""
    common = git.said("rev-parse", "--git-common-dir") or own
    return own, os.path.join(git.root, common)


def read_status(git: Git) -> Status:
    root = git.root
    if not os.path.isdir(root):
        return Status(root, GONE)
    try:
        top = top_of(git)
        if top is None or os.path.realpath(top) != os.path.realpath(root):
            return Status(root, FOLDER)
        return _read_status(git)
    except GitError as exc:
        kind = exc.refusal.kind
        if kind == g.GONE:
            return Status(root, GONE)
        if kind in (g.NO_GIT, g.NOT_REPO):
            return Status(root, FOLDER, no_git=kind == g.NO_GIT)
        if kind == g.STOPPED:
            raise
        return Status(root, REPO, problem=exc.refusal)


def _read_status(git: Git) -> Status:
    root = git.root
    answer = git.run(g.status())
    if answer.code:
        raise GitError(g.sort(answer))
    s = parse_status(root, os.fsdecode(answer.out))
    remotes = tuple((git.said("remote") or "").split())
    own, common = _folders(git)
    fetched, failed = _fetched(own, common)
    s = replace(s, remotes=remotes, operation=_operation(own), fetched=fetched, fetch_failed=failed)
    if s.branch:
        s = _with_upstream(git, s)
    if s.head:
        when = git.said("log", "-1", "--no-show-signature", "--format=%ct", s.head)
        s = replace(s, last=float(when) if when else None, unpushed=_unpushed(git, s))
    return s


def _with_upstream(git: Git, s: Status) -> Status:
    form = "%(upstream:short)%00%(upstream:remotename)%00%(upstream:remoteref)%00"
    said = git.said("for-each-ref", f"--format={form}", f"refs/heads/{s.branch}") or ""
    upstream, remote, ref = [*said.split("\0"), "", "", ""][:3]
    if upstream or s.upstream:
        ref = ref.removeprefix("refs/heads/")
        return replace(s, upstream=upstream or s.upstream, remote=remote, remote_branch=ref)
    remote = "origin" if "origin" in s.remotes else s.remotes[0] if len(s.remotes) == 1 else ""
    return replace(s, remote=remote, remote_branch=s.branch if remote else "", gone=False)


def _unpushed(git: Git, s: Status) -> int:
    if s.upstream and not s.gone:
        return s.ahead
    if not s.remotes:
        return 0
    return int(git.said("rev-list", "--count", s.head, "--not", "--remotes") or 0)


def _fetched(own: str, common: str) -> tuple[float | None, bool]:
    """When FETCH_HEAD was written, and whether that fetch brought nothing (git empties the file
    first, so a fetch that failed leaves it empty)."""
    found = []
    for folder in {own, common}:
        try:
            st = os.stat(os.path.join(folder, "FETCH_HEAD"))
            found.append((st.st_mtime, st.st_size == 0))
        except OSError:
            continue
    return max(found) if found else (None, False)


def _operation(own: str) -> str:
    for name, what in (
        ("rebase-merge", "rebase"),
        ("rebase-apply", "rebase"),
        ("MERGE_HEAD", "merge"),
        ("CHERRY_PICK_HEAD", "cherry-pick"),
        ("REVERT_HEAD", "revert"),
    ):
        if os.path.exists(os.path.join(own, name)):
            return what
    return ""


def parse_status(root: str, text: str) -> Status:
    """``git status --porcelain=v2 --branch -z``."""
    parts = text.split("\0")
    known: dict[str, str] = {}
    staged: list[FileRow] = []
    changes: list[FileRow] = []
    conflicts: list[FileRow] = []
    at = stats = 0

    def on_disk(path: str) -> tuple[float | None, tuple]:
        nonlocal stats
        stats += 1
        if stats > MAX_STATS:
            return None, ()
        try:
            st = os.lstat(os.path.join(root, path))
            return st.st_mtime, (st.st_mtime_ns, st.st_size, st.st_mode)
        except OSError:
            return None, ()

    while at < len(parts):
        entry = parts[at]
        at += 1
        kind = entry[:1]
        if kind == "#":
            key, _, value = entry[2:].partition(" ")
            known[key] = value
        elif kind in ("1", "2"):
            some = entry.split(" ", 9 if kind == "2" else 8)
            _, xy, sub, _, m_index, _, h_head, h_index = some[:8]
            path, old = some[-1], ""
            if kind == "2":
                old = parts[at]
                at += 1
            special = SUBMODULE if sub.startswith("S") else ""
            when, stat = on_disk(path)
            x, y = (_LETTER.get(c, c) for c in xy)
            if x != ".":
                from_old = old if xy[0] in "RC" else ""
                stamp = (h_head, h_index, m_index)
                staged.append(FileRow(root, path, INDEX, x, from_old, when, special, stamp))
            if y != ".":
                from_old = old if xy[1] in "RC" else ""
                stamp = (h_index, *stat, sub)
                changes.append(FileRow(root, path, DISK, y, from_old, when, special, stamp))
        elif kind == "u":
            path = entry.split(" ", 10)[-1]
            when, stat = on_disk(path)
            conflicts.append(FileRow(root, path, DISK, CONFLICT, when=when, stamp=stat))
        elif kind == "?":
            path = entry[2:]
            when, stat = on_disk(path)
            special = NESTED if path.endswith("/") else ""
            row = FileRow(root, path.rstrip("/"), DISK, UNTRACKED, "", when, special, stat)
            changes.append(row)
    for some in (staged, changes, conflicts):  # git puts the new files last
        some.sort(key=lambda r: (r.path.casefold(), r.path))
    head, oid = known.get("branch.head", ""), known.get("branch.oid", "")
    upstream, counts = known.get("branch.upstream", ""), known.get("branch.ab", "")
    ahead, behind = (int(n[1:]) for n in counts.split()) if counts else (0, 0)
    born = oid != "(initial)"
    return Status(
        root,
        branch="" if head == "(detached)" else head,
        head=oid if born else "",
        upstream=upstream,
        gone=bool(upstream) and not counts and born,
        ahead=ahead,
        behind=behind,
        staged=tuple(staged),
        changes=tuple(changes),
        conflicts=tuple(conflicts),
    )


# ---- branches and commits ---------------------------------------------------------------------
_BRANCH = (
    "%(HEAD)", "%(refname:lstrip=2)", "%(upstream:short)", "%(upstream:track)",
    "%(committerdate:unix)", "%(worktreepath)",
)  # fmt: skip


def read_branches(git: Git) -> tuple[Branch, ...]:
    form = "%00".join(_BRANCH) + "%00"
    out = git.ask("for-each-ref", "--sort=-committerdate", f"--format={form}", "refs/heads")
    cells, n, found = os.fsdecode(out).split("\0"), len(_BRANCH), []
    for i in range(0, len(cells) - n, n):
        head, name, upstream, track, when, where = cells[i : i + n]
        numbers = dict(p.split() for p in track.strip("[]").split(", ") if " " in p)
        current = head.strip("\n") == "*"
        found.append(
            Branch(
                git.root,
                name,
                current,
                upstream,
                track == "[gone]",
                int(numbers.get("ahead", 0)),
                int(numbers.get("behind", 0)),
                float(when) if when else None,
                "" if current else where,
            )
        )
    return tuple(sorted(found, key=lambda b: not b.current))


_COMMIT = ("%H", "%P", "%an", "%ct", "%s")


def read_commits(git: Git, s: Status, most: int = COMMITS, start: str = "") -> tuple[Commit, ...]:
    """The newest commits of ``start`` (else of HEAD)."""
    start = start or s.head
    if not start:
        return ()
    form = "--format=" + "%x00".join(_COMMIT)
    out = git.ask("log", "-z", "--no-show-signature", f"-{most}", form, "--end-of-options", start)
    waiting: set[str] = set()
    if s.remotes:
        there = [f"^{s.upstream}"] if s.upstream and not s.gone else ["--not", "--remotes"]
        ids = git.said("rev-list", f"--max-count={max(most * 5, 500)}", start, *there)
        waiting = set((ids or "").split())
    cells, n, found = os.fsdecode(out).split("\0"), len(_COMMIT), []
    for i in range(0, len(cells) - n + 1, n):
        ident, parents, author, when, subject = cells[i : i + n]
        pushed = ident not in waiting if s.remotes else None
        found.append(
            Commit(git.root, ident, subject, author, float(when), tuple(parents.split()), pushed)
        )
    return tuple(found)


def commit_id(git: Git, name: str) -> str:
    """A commit's full id; GitError when there is none of this name."""
    ident = git.said("rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}")
    if not name or not ident:
        raise g.refuse(g.OTHER, f"There is no commit {name or '(none)'} here.")
    return ident


def before(git: Git, commit: str) -> str:
    """What a commit is compared with: its first parent, or nothing at all for the first one."""
    parent = git.said("rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^1")
    return parent or (git.said("hash-object", "-t", "tree", "--stdin") or "")


def read_touched(git: Git, commit: str) -> tuple[FileRow, ...]:
    """The files a commit changed."""
    base = before(git, commit)
    out = git.ask("diff-tree", "-r", "-z", "-M", "--name-status", base, commit)
    cells, found = os.fsdecode(out).split("\0"), []
    while len(cells) > 1:
        letter, path, old = cells.pop(0)[:1], cells.pop(0), ""
        if letter in "RC":
            old, path = path, cells.pop(0)
        old = old if letter == RENAMED else ""
        found.append(FileRow(git.root, path, commit, _LETTER.get(letter, letter), old))
    return tuple(found)


def read_push(git: Git) -> Push:
    """What a push would do now; GitError with the reason when it cannot be offered."""
    s = read_status(git)
    if s.problem is not None:
        raise GitError(s.problem)
    if why := push_off(s):
        raise g.refuse(g.OTHER, why)
    new = not s.upstream or s.gone
    not_there = ("--not", f"--remotes={s.remote}") if new else (f"^{s.upstream}",)
    count = int(git.said("rev-list", "--count", s.head, *not_there) or 0)
    commits = read_commits(git, s, min(count, COMMITS)) if count else ()
    return Push(git.root, s.branch, s.remote, s.remote_branch, s.head, new, commits, count)


def push_off(s: Status) -> str:
    """Why nothing can be pushed; "" when something can."""
    if s.kind != REPO:
        return "This is a plain folder"
    if not s.remotes:
        return "This repository has no remote"
    if s.operation:
        return operation_text(s)
    if not s.head:
        return "There are no commits yet"
    if s.detached:
        return "Create a branch first"
    if s.local_upstream:
        return f"This branch follows {s.upstream}, a branch in this repository"
    if not s.remote:
        return "Set this branch's upstream first."
    if s.upstream and not s.gone and not s.ahead:
        return "Nothing to push"
    return ""


def operation_text(s: Status) -> str:
    article = "A" if s.operation[:1] not in "aeiou" else "An"
    return f"{article} {s.operation} is in progress. Finish it in VS Code or a terminal."


# ---- files ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Files:
    paths: tuple[str, ...]
    submodules: frozenset[str] = frozenset()
    stopped: bool = False  # a search in a plain folder that did not see everything


def read_files(git: Git) -> Files:
    """What git tracks, and new files it does not ignore."""
    paths: dict[str, None] = {}
    submodules = set()
    for entry in os.fsdecode(git.ask("ls-files", "-s", "-z")).split("\0"):
        if entry:
            facts, _, path = entry.partition("\t")
            paths[path] = None
            if facts.startswith("160000"):
                submodules.add(path)
    others = git.ask("ls-files", "-o", "--exclude-standard", "-z")
    for path in os.fsdecode(others).split("\0"):
        if path.endswith("/"):  # a repository inside this one
            submodules.add(path := path.rstrip("/"))
        if path:
            paths[path] = None
    return Files(tuple(paths), frozenset(submodules))


# ---- everything a card shows, at one moment ---------------------------------------------------
CHANGES, FILES, BRANCHES, RECENT = "changes", "files", "branches", "commits"


@dataclass(frozen=True)
class Want:
    """What a root's card shows now, so what has to be read."""

    root: str
    parts: frozenset[str] = frozenset()
    commits: int = COMMITS
    commit: frozenset[str] = frozenset()  # the unfolded ones
    unfolded: frozenset[str] = frozenset()  # folders
    limits: tuple[tuple[str, int], ...] = ()  # folders that show more rows
    find: bool = False


@dataclass(frozen=True)
class Reading:
    status: Status
    branches: tuple[Branch, ...] | None = None
    commits: tuple[Commit, ...] | None = None
    touched: Mapping[str, tuple[FileRow, ...]] = field(default_factory=dict)
    files: Files | None = None
    tree: t.Folder | None = field(default=None, repr=False, compare=False)
    times: Mapping[str, float] = field(default_factory=dict)
    walked: Files | None = None
    problem: Refusal | None = None  # a part that could not be read


def read_root(git: Git, want: Want, last: Reading | None = None) -> Reading:
    s = read_status(git)
    out = Reading(s)
    if s.kind == GONE or s.problem is not None:
        return out
    if s.kind == FOLDER:
        if FILES not in want.parts:
            return out
        top = t.levels(git.root, want.unfolded)
        walked = last.walked if last is not None else None
        if want.find and walked is None:
            paths, stopped = t.walk(git.root)
            walked = Files(tuple(paths), stopped=stopped)
        elif not want.find:
            walked = None
        return replace(out, tree=top, times=_times(git.root, top, want), walked=walked)
    try:
        if BRANCHES in want.parts:
            out = replace(out, branches=read_branches(git))
        if RECENT in want.parts:
            commits = read_commits(git, s, want.commits + 1)  # one more: is there a next page?
            known = last.touched if last is not None else {}
            here = {c.id for c in commits}
            touched = {
                c: known.get(c) if c in known else read_touched(git, c)
                for c in sorted(want.commit & here)
            }
            out = replace(out, commits=commits, touched=touched)
        if FILES in want.parts:
            files = read_files(git)
            letters = s.letters()
            same = last is not None and last.files == files and last.tree is not None
            if same and last.status.letters() == letters:
                top = last.tree
            else:
                top = t.build(files.paths, letters)
            out = replace(out, files=files, tree=top, times=_times(git.root, top, want))
    except GitError as exc:
        if exc.refusal.kind == g.STOPPED:
            raise
        out = replace(out, problem=exc.refusal)
    return out


def _times(root: str, top: t.Folder, want: Want) -> dict[str, float]:
    """The times of the files that are seen."""
    out = {}
    for row in t.rows(top, want.unfolded, dict(want.limits)):
        if row.kind == "file":
            try:
                out[row.path] = os.lstat(os.path.join(root, row.path)).st_mtime
            except OSError:
                continue
    return out


def find_paths(reading: Reading) -> Sequence[str]:
    files = reading.walked or reading.files
    return files.paths if files is not None else ()
