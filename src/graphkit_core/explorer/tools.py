"""The Explorer's tools for agents: the app's chat, and Claude Code over the editor link (brief,
section 10).

Reading is free, within limits: nothing outside the repository, nothing git ignores, and not the
content of files whose names say they hold secrets. Staging, committing and switching branch need
approval and name their repository. There is no tool to push, fetch or pull, or to change the list:
those are the person's.

git takes time, so a handler gives a ``Later``. Which repository a call means is settled when it
arrives, not when git runs.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from fnmatch import fnmatchcase
from typing import Any, Protocol

from graphkit_core.explorer import actions, tree
from graphkit_core.explorer import git as g
from graphkit_core.explorer.diff import (
    COMMIT,
    NOT_STAGED,
    STAGED,
    DiffRef,
    as_text,
    blob,
    is_binary,
    read_diff,
    ref_of,
)
from graphkit_core.explorer.git import Git
from graphkit_core.explorer.read import (
    COMMITS,
    FOLDER,
    GONE,
    REPO,
    WORD,
    FileRow,
    Status,
    commit_id,
    read_branches,
    read_commits,
    read_files,
    read_status,
    read_touched,
)
from graphkit_core.explorer.state import Explorer, branch_words
from graphkit_core.explorer.words import shown
from graphkit_core.node_text import file_lines
from graphkit_core.tools import Later, ToolSpec, Words, counted, detail, grouped, named

GROUP = "explorer"
SECRET = (
    ".env", ".env.*", "secrets.*", "credentials*", "*.pem", "*.key", "id_rsa*", "id_ed25519*",
)  # fmt: skip
MAX_ROWS = 200  # of any list
MAX_LINES = 1000  # of a file, at once
MAX_BYTES = 8_000_000


class Host(Protocol):
    """What runs git for the tools, and says which repository a call without one means."""

    explorer: Explorer

    def tools_root(self) -> str: ...

    def read(self, root: str, job: Callable[[Git], Any]) -> Later: ...

    def write(self, root: str, what: str, job: Callable[[Git], Any]) -> Later: ...


class Refused(ValueError):
    """Told to the agent as it is."""


# ---- what an agent may read
def is_secret(path: str) -> bool:
    name = os.path.basename(path).casefold()
    return any(fnmatchcase(name, pattern) for pattern in SECRET)


def check_path(git: Git, path: str, repository: bool = True) -> str:
    """The path as git names it; Refused when an agent may not read what it leads to."""
    if not path or "\0" in path or os.path.isabs(path):
        raise Refused("path: a file's path inside the repository, as repo_files gives it")
    path = os.path.normpath(path)
    top = os.path.realpath(git.root)
    real = os.path.realpath(os.path.join(top, path))
    if path.split(os.sep)[0] == ".." or os.path.commonpath([top, real]) != top or real == top:
        raise Refused(f"{shown(path)} leads outside the repository")
    leads_to = os.path.relpath(real, top)
    for one in dict.fromkeys((path, leads_to)):
        if any(part.casefold() == ".git" for part in one.split(os.sep)):
            raise Refused(f"{shown(path)} is git's own")
        if is_secret(one):
            raise Refused(f"{shown(path)}: its name says it holds a secret, so it is not read")
    if repository:
        parent = os.path.dirname(os.path.join(top, path))
        linked = os.path.realpath(parent) != parent  # git does not look behind a link
        for one in {leads_to} if linked else {path, leads_to}:
            code = git.run(g.ignored(one)).code
            if code == 0:
                raise Refused(f"{shown(path)} is ignored by git, so it is not read")
            if code != 1:
                raise Refused(f"{shown(path)} is not a file of this repository")
    return path


def _repository(git: Git) -> Status:
    s = read_status(git)
    if s.problem is not None:
        raise Refused(s.problem.text)
    if s.kind != REPO:
        raise Refused(
            g.WORDS[g.GONE] if s.kind == GONE else "It is a plain folder, not a repository"
        )
    return s


# ---- what each tool gives back
def _files(rows: Sequence[FileRow]) -> dict[str, Any]:
    out = []
    for r in rows[:MAX_ROWS]:
        one = {"path": r.path, "change": WORD.get(r.letter, r.letter)}
        out.append(one | ({"was": r.old_path} if r.old_path else {}))
    return {"count": len(rows), "files": out}


def _status(git: Git) -> dict[str, Any]:
    s = _repository(git)
    out: dict[str, Any] = {
        "branch": branch_words(s),
        "last_commit": s.head,
        "upstream": s.upstream or None,
        "ahead": s.ahead,
        "behind": s.behind,
        "staged": _files(s.staged),
        "not_staged": _files(s.changes),
    }
    if s.conflicts:
        out["conflicts"] = _files(s.conflicts)
    if s.operation:
        out["in_progress"] = s.operation
    if s.gone:
        out["upstream_gone"] = True
    return out


def _list(git: Git, folder: str, text: str, limit: int) -> dict[str, Any]:
    if read_status(git).kind == FOLDER:
        paths, stopped = tree.walk(git.root)
    else:
        _repository(git)
        paths, stopped = list(read_files(git).paths), False
    folder = os.path.normpath(folder).strip("/") if folder else ""
    if folder and folder != ".":
        paths = [p for p in paths if p.startswith(folder + "/")]
    if text:
        found, n = tree.find(paths, text, limit)
        paths = [f.path for f in found]
    else:
        n, paths = len(paths), sorted(paths)[:limit]
    out: dict[str, Any] = {"count": n, "files": paths}
    return out | ({"stopped_early": True} if stopped else {})


def _file(git: Git, path: str, first: int, last: int, commit: str) -> dict[str, Any]:
    kind = read_status(git).kind
    if commit:
        _repository(git)
    path = check_path(git, path, kind == REPO)
    if commit:
        ident = commit_id(git, commit)
        data = blob(git, ident, path, MAX_BYTES)
    else:
        ident, real = "", os.path.realpath(os.path.join(git.root, path))
        data = None
        if os.path.isfile(real):
            with open(real, "rb") as f:
                data = f.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise Refused(f"{shown(path)} is too large to read here")
    if data is None:
        raise Refused(f"There is no file {shown(path)}{' at that commit' if commit else ''}")
    if is_binary(data):
        return {"path": path, "binary": True, "bytes": len(data)}
    lines = file_lines(data)
    last = min(last or first + MAX_LINES - 1, first + MAX_LINES - 1, len(lines))
    out = {"path": path, "lines": f"{first}-{last} of {len(lines)}"}
    if ident:
        out["commit"] = ident
    return out | {"text": "\n".join(lines[first - 1 : last])}


def _diff(git: Git, path: str, which: str, commit: str) -> dict[str, Any]:
    s = _repository(git)
    path = check_path(git, path)
    if which == COMMIT:
        ident = commit_id(git, commit)
        rows: Sequence[FileRow] = read_touched(git, ident)
    else:
        ident, rows = "", s.staged if which == STAGED else s.changes
    row = next((r for r in rows if r.path == path), None)
    if row is None:
        return {"path": path, "difference": "none"}
    if row.old_path:
        check_path(git, row.old_path)
    ref: DiffRef = ref_of(row)
    found = read_diff(git, ref)
    out = {"path": path, "which": ref.words}
    return out | {"difference": as_text(found.change) if found.change else found.note}


def _commits(git: Git, limit: int, branch: str) -> dict[str, Any]:
    s = _repository(git)
    start = commit_id(git, branch) if branch else ""
    some = read_commits(git, s, limit, start)
    return {
        "commits": [
            {"id": c.id, "subject": c.subject, "author": c.author, "time": int(c.when)}
            | ({} if c.pushed is None else {"pushed": c.pushed})
            for c in some
        ]
    }


def _branches(git: Git) -> dict[str, Any]:
    _repository(git)
    some = read_branches(git)
    return {
        "count": len(some),
        "branches": [
            {"name": b.name, "current": b.current, "upstream": b.upstream or None}
            | ({"upstream_gone": True} if b.gone else {"ahead": b.ahead, "behind": b.behind})
            | ({"open_in": b.worktree} if b.worktree else {})
            for b in some[:MAX_ROWS]
        ],
    }


# ---- the tools
_REPO = {"type": "string", "description": "The repository's name, as explorer_repos gives it"}
_PATHS = {
    "type": "array",
    "items": {"type": "string"},
    "description": "Paths as repo_status gives them",
}


def _schema(properties: Mapping[str, Any], *required: str) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"repo": _REPO, **properties},
        "required": list(required),
        "additionalProperties": False,
    }


def _number(text: str, most: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "integer", "minimum": 1, "description": text}
    return out | ({"maximum": most} if most else {})


def explorer_tools(host: Host) -> list[ToolSpec]:
    ex = host.explorer

    def names(schema: Mapping[str, Any]) -> Mapping[str, Any]:
        """The schema with the repositories there are now."""
        some = list(ex.roots.names().values())
        if not some:
            return schema
        properties = dict(schema["properties"]) | {"repo": {**_REPO, "enum": some}}
        return {**schema, "properties": properties}

    def root_of(repo: str) -> tuple[str, str]:
        if repo:
            found = ex.roots.named(repo)
            if found is None:
                raise Refused(f"There is no repository {repo} in the Explorer")
            return found.path, repo
        path = host.tools_root()
        if not path:
            raise Refused("The Explorer lists no repository: the person adds them")
        if ex.roots.get(path) is None:
            raise Refused("This conversation's repository is not in the Explorer any more")
        return path, ex.roots.name(path)

    def read(repo: str, job: Callable[[Git], dict[str, Any]]) -> Later:
        path, name = root_of(repo)
        return host.read(path, lambda git: {"repository": name, **job(git)})

    def write(repo: str, what: str, job: Callable[[Git], actions.Done]) -> Later:
        if not repo:
            raise Refused("repo: name the repository to change")
        path, name = root_of(repo)

        def run(git: Git) -> dict[str, Any]:
            done = job(git)
            out = {"repository": name, "done": done.text}
            return out | ({"commit": done.commit} if done.commit else {})

        return host.write(path, what, run)

    def repos() -> dict[str, Any]:
        out = []
        for path, name in ex.roots.names().items():
            s = ex.status(path)
            one: dict[str, Any] = {"name": name, "path": path, "active": path == ex.active}
            if s is None:
                one["state"] = "not read yet"
            elif s.kind != REPO:
                one["state"] = "plain folder" if s.kind == FOLDER else "folder not found"
            else:
                one |= {"branch": branch_words(s), "changed": s.changed}
                one |= {"ahead": s.ahead, "behind": s.behind}
            out.append(one)
        return {"repositories": out}

    def diff(path: str, which: str = NOT_STAGED, commit: str = "", repo: str = "") -> Later:
        if (which == COMMIT) != bool(commit):
            raise Refused("commit: needed with which = commit, and only then")
        return read(repo, lambda git: _diff(git, path, which, commit))

    def switch(repo: str, branch: str, create: bool = False) -> Later:
        act = actions.create if create else actions.switch
        return write(repo, "create" if create else "switch", lambda git: act(git, branch))

    changes = "This changes the repository on disk. "

    def _in(a: Mapping[str, Any]) -> tuple[str, str]:
        """The repository's name, and its branch as the Explorer last read it."""
        found = ex.roots.named(a["repo"])
        s = ex.status(found.path) if found is not None else None
        return a["repo"], branch_words(s) if s is not None and s.kind == REPO else ""

    def _repo_stage_words(a: Mapping[str, Any]) -> Words:
        files = counted(len(a["files"]), "file")
        return Words(
            f"Stage {files} in {a['repo']}?", f"Stage {files}", details=detail(files=a["files"])
        )

    def _repo_unstage_words(a: Mapping[str, Any]) -> Words:
        files = counted(len(a["files"]), "file")
        return Words(
            f"Take {files} out of the next commit in {a['repo']}?",
            f"Take out {files}",
            details=(*detail(files=a["files"]), "The files stay as they are on disk."),
        )

    def _repo_commit_words(a: Mapping[str, Any]) -> Words:
        files, (repo, branch) = counted(len(a["files"]), "file"), _in(a)
        return Words(
            f"Commit {files} to {branch} in {repo}?" if branch else f"Commit {files} in {repo}?",
            f"Commit {files}",
            details=detail(message=a["message"], files=a["files"]),
        )

    def _repo_switch_words(a: Mapping[str, Any]) -> Words:
        (repo, now), to = _in(a), a["branch"]
        if a.get("create"):
            return Words(
                f"Create the branch {named(to)} in {repo} and switch to it?",
                f"Create {to}",
                details=detail(now_on=now),
            )
        return Words(
            f"Switch {repo} from {now} to {to}?" if now else f"Switch {repo} to {to}?",
            f"Switch to {to}",
        )

    return grouped(
        GROUP,
        [
            ToolSpec(
                "explorer_repos",
                "The repositories and folders the person has in the Explorer panel, with branch, "
                "number of changed files, commits ahead and behind, and which one is active.",
                repos,
            ),
            ToolSpec(
                "repo_status",
                "A repository's branch and its changed files, staged and not staged.",
                lambda repo="": read(repo, _status),
                _schema({}),
                live=names,
            ),
            ToolSpec(
                "repo_files",
                "Paths of a repository's files (tracked, or new and not ignored), all or by "
                "folder or part of a name.",
                lambda folder="", text="", limit=MAX_ROWS, repo="": read(
                    repo, lambda git: _list(git, folder, text, min(limit, MAX_ROWS))
                ),
                _schema(
                    {
                        "folder": {"type": "string", "description": "Only files below it"},
                        "text": {"type": "string", "description": "Part of the name or path"},
                        "limit": _number(f"At most {MAX_ROWS}"),
                    }
                ),
                live=names,
            ),
            ToolSpec(
                "repo_file",
                f"Lines of a file, on disk or at a commit; at most {MAX_LINES} at once. Files git "
                "ignores and files that hold secrets by their name are not read.",
                lambda path, first=1, last=0, commit="", repo="": read(
                    repo, lambda git: _file(git, path, first, last, commit)
                ),
                _schema(
                    {
                        "path": {"type": "string"},
                        "first": _number("First line (default 1)"),
                        "last": _number("Last line"),
                        "commit": {"type": "string", "description": "Read it at this commit"},
                    },
                    "path",
                ),
                live=names,
            ),
            ToolSpec(
                "repo_diff",
                "What changed in one file: not staged (the default), staged, or in a commit.",
                diff,
                _schema(
                    {
                        "path": {"type": "string"},
                        "which": {"type": "string", "enum": [NOT_STAGED, STAGED, COMMIT]},
                        "commit": {"type": "string", "description": "With which = commit"},
                    },
                    "path",
                ),
                live=names,
            ),
            ToolSpec(
                "repo_commits",
                "The latest commits, of the current branch or another, and whether each is pushed.",
                lambda limit=COMMITS, branch="", repo="": read(
                    repo, lambda git: _commits(git, min(limit, 100), branch)
                ),
                _schema({"limit": _number("At most 100"), "branch": {"type": "string"}}),
                live=names,
            ),
            ToolSpec(
                "repo_branches",
                "The local branches, the current one first, with upstream, ahead and behind.",
                lambda repo="": read(repo, _branches),
                _schema({}),
                live=names,
            ),
            ToolSpec(
                "repo_stage",
                changes + "Stages the files named, as they are now.",
                lambda repo, files: write(repo, "stage", lambda git: actions.stage(git, files)),
                _schema({"files": _PATHS}, "repo", "files"),
                needs_approval=True,
                words=_repo_stage_words,
                effect="write",
                live=names,
            ),
            ToolSpec(
                "repo_unstage",
                changes + "Takes the files named out of the next commit; the files stay as they "
                "are on disk.",
                lambda repo, files: write(repo, "unstage", lambda git: actions.unstage(git, files)),
                _schema({"files": _PATHS}, "repo", "files"),
                needs_approval=True,
                words=_repo_unstage_words,
                effect="write",
                live=names,
            ),
            ToolSpec(
                "repo_commit",
                changes + "Commits what is staged. files: every staged file, as repo_status lists "
                "them; if they are not exactly the staged ones, nothing is committed.",
                lambda repo, message, files: write(
                    repo, "commit", lambda git: actions.commit(git, message, paths=files)
                ),
                _schema(
                    {"message": {"type": "string"}, "files": _PATHS}, "repo", "message", "files"
                ),
                needs_approval=True,
                words=_repo_commit_words,
                effect="write",
                live=names,
            ),
            ToolSpec(
                "repo_switch",
                changes + "Switches to a local branch, or creates one at the last commit and "
                "switches to it.",
                switch,
                _schema(
                    {
                        "branch": {"type": "string"},
                        "create": {"type": "boolean", "description": "Make a new branch"},
                    },
                    "repo",
                    "branch",
                ),
                needs_approval=True,
                words=_repo_switch_words,
                effect="write",
                live=names,
            ),
        ],
    )


__all__ = ["GROUP", "Host", "Refused", "check_path", "explorer_tools", "is_secret"]
