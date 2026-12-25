"""One file's difference, of four kinds, as the ``Change`` the review page shows (brief, section 6):
not staged (the staged version and the disk), staged (the last commit and the staged version), a
new file (all of it added), and what a commit did to it."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, replace

from graphkit_core.exhibit.change import (
    MAX_BYTES,
    Change,
    ChangeExhibit,
    change_exhibit,
    change_of,
    questions,
)
from graphkit_core.exhibit.change_page import change_page
from graphkit_core.exhibit.places import Lines
from graphkit_core.explorer import git as g
from graphkit_core.explorer.git import Git, GitError
from graphkit_core.explorer.read import (
    DISK,
    INDEX,
    UNTRACKED,
    FileRow,
    Reading,
    before,
)
from graphkit_core.explorer.words import shown, split
from graphkit_core.node_text import file_lines

NOT_STAGED, STAGED, NEW, COMMIT = "not staged", "staged", "new file", "commit"
MAX_NEW = 2_000_000  # bytes of a new file
SNIFF = 8000  # bytes git looks at to tell a binary file

TOO_LARGE = "Too large to show here"
BINARY = "Binary file: nothing to show line by line."
SAME = "No difference any more."


@dataclass(frozen=True)
class DiffRef:
    """Which difference: enough to read it again."""

    root: str
    path: str
    kind: str
    commit: str = ""
    old_path: str = ""

    @property
    def words(self) -> str:
        return f"commit {self.commit[:7]}" if self.kind == COMMIT else self.kind


@dataclass(frozen=True)
class Shown:
    """A difference that was read: the change, or the words that stand in its place."""

    ref: DiffRef
    change: Change | None = None
    note: str = ""
    details: str = ""


def ref_of(row: FileRow) -> DiffRef:
    kind = {DISK: NOT_STAGED, INDEX: STAGED}.get(row.revision, COMMIT)
    if row.letter == UNTRACKED:
        kind = NEW
    commit = row.revision if kind == COMMIT else ""
    return DiffRef(row.root, row.path, kind, commit, row.old_path)


def head_words(ref: DiffRef) -> tuple[str, str, str]:
    """The header line: file name, folder, and which difference it is."""
    name, folder = split(ref.path)
    return shown(name), shown(folder), f"{ref.words} · read only"


def stamp(ref: DiffRef, reading: Reading | None) -> object:
    """Something that changes when the difference may have; None: the file is not listed (now)."""
    if ref.kind == COMMIT:
        return ref.commit
    if reading is None:
        return None
    s = reading.status
    rows = s.staged if ref.kind == STAGED else (*s.changes, *s.conflicts)
    return next((r.stamp for r in rows if r.path == ref.path), None)


def is_binary(data: bytes) -> bool:
    return b"\0" in data[:SNIFF]


def disk_bytes(root: str, path: str, most: int) -> bytes | None:
    """A file as git sees it: a link is its target's name. None: not there, or no file."""
    where = os.path.join(root, path)
    try:
        st = os.lstat(where)
        if stat.S_ISLNK(st.st_mode):
            return os.fsencode(os.readlink(where))
        if not stat.S_ISREG(st.st_mode):
            return None
        with open(where, "rb") as f:
            data = f.read(most + 1)
    except OSError:
        return None
    if len(data) > most:
        raise g.refuse(g.TOO_LARGE)
    return data


def blob(git: Git, revision: str, path: str, most: int) -> bytes | None:
    """A file at a commit, or staged (``INDEX``); None when it is not there."""
    name = f":{path}" if revision == INDEX else f"{revision}:{path}"
    try:
        return git.ask("cat-file", "blob", name, most=most)
    except GitError as exc:
        if exc.refusal.kind == g.OTHER:
            return None
        raise


def read_diff(git: Git, ref: DiffRef) -> Shown:
    """The difference now. It never fails: what stands in its way is its ``note``."""
    try:
        change = _new(git, ref) if ref.kind == NEW else _compared(git, ref)
    except GitError as exc:
        if exc.refusal.kind == g.STOPPED:
            raise
        return Shown(ref, None, exc.refusal.text, exc.refusal.details)
    if change is None:
        return Shown(ref, None, SAME)
    if any(f.binary for f in change.files):
        return Shown(ref, None, BINARY)
    return Shown(ref, change)


def _compared(git: Git, ref: DiffRef) -> Change | None:
    base, head = {
        NOT_STAGED: (INDEX, DISK),
        STAGED: ("HEAD", INDEX),
    }.get(ref.kind) or (before(git, ref.commit), ref.commit)
    sides = {NOT_STAGED: (), STAGED: ("--cached",)}.get(ref.kind, (base, head))
    paths = [p for p in (ref.old_path, ref.path) if p]
    names, patch = (git.ask(*q, "--", *paths, most=MAX_BYTES) for q in questions(*sides))
    cells = [c for c in names.split(b"\0") if c]
    if not cells or cells[0][:1] == b"U":
        return None

    def lines(revision: str, path: str) -> list[str] | None:
        if revision == DISK:
            data = disk_bytes(git.root, path, MAX_BYTES)
        else:
            data = blob(git, revision, path, MAX_BYTES)
        return None if data is None else file_lines(data)

    # the paths by name, not as the diff has them: there, bytes that are no UTF-8 are lost
    old = ref.old_path or ref.path
    made = change_of(names, patch, lambda _: lines(base, old), lambda _: lines(head, ref.path),
                     base, head)  # fmt: skip
    return _readable(made)


def _new(git: Git, ref: DiffRef) -> Change | None:
    data = disk_bytes(git.root, ref.path, MAX_NEW)
    if data is None:
        return None
    name = os.fsencode(ref.path)
    head = b"diff --git a/x b/x\nnew file mode 100644\n"
    if is_binary(data):
        patch = head + b"Binary files /dev/null and b/x differ\n"
        lines: list[str] = []
    else:
        lines = file_lines(data)
        rows = data.split(b"\n")
        whole = rows[-1] == b""
        rows = rows[:-1] if whole else rows
        patch = head
        if data:
            patch += b"@@ -0,0 +1,%d @@\n" % len(rows)
            patch += b"".join(b"+" + r + b"\n" for r in rows)
            patch += b"" if whole else b"\\ No newline at end of file\n"
    none = lambda _: None  # noqa: E731
    made = change_of(b"A\0" + name + b"\0", patch, none, lambda _: lines, INDEX, DISK)
    return _readable(made)


def _readable(change: Change) -> Change:
    """Its names as they can be shown."""
    files = tuple(replace(f, path=shown(f.path), old_path=shown(f.old_path)) for f in change.files)
    return replace(change, files=files)


MAX_SHOWN = 2000  # rows on the page at first; the rest is behind the page's own "show more"
_VIEWED = re.compile(r' {4}<a href="ev:viewed:[^>]*>[^<]*</a>')


def exhibit_of(shown_: Shown) -> ChangeExhibit | None:
    """The change as the review page's exhibit: open, whatever its size, but not all of it."""
    if shown_.change is None:
        return None
    made = change_exhibit(shown_.change, shown_.ref.path, shown(shown_.ref.path))
    left, parts = MAX_SHOWN, []
    for p in made.parts:
        if left <= 0:
            break
        parts.append(Lines(p.first, min(p.last, p.first + left - 1)))
        left -= p.last - p.first + 1
    return replace(made, folded=frozenset(), parts=tuple(parts))


def page_of(exhibit: ChangeExhibit, dark: bool, colours: str) -> str:
    """The review's page, without its box to tick: nothing is reviewed here."""
    return _VIEWED.sub("", change_page(exhibit, dark, colours))


def as_text(change: Change) -> str:
    """The changed parts as plain text with their signs, for an agent."""
    signs = {"same": " ", "added": "+", "removed": "-", "note": "\\ "}
    out = []
    for f in change.files:
        status = f" ({f.status})" if f.status else ""
        out.append(f"{f.title}{status} +{f.added} -{f.removed}")
        for h in f.hunks:
            rows = change.rows[h.first - 1 : h.last]
            old = next((r.old for r in rows if r.old), 0)
            new = next((r.new for r in rows if r.new), 0)
            out.append(f"@@ from line {old}, now line {new} @@")
            out += [signs[r.kind] + r.text for r in rows]
    return "\n".join(out)


__all__ = [
    "BINARY",
    "COMMIT",
    "NEW",
    "NOT_STAGED",
    "SAME",
    "STAGED",
    "TOO_LARGE",
    "DiffRef",
    "Shown",
    "as_text",
    "exhibit_of",
    "head_words",
    "page_of",
    "read_diff",
    "ref_of",
    "stamp",
]
