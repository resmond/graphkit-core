"""A repository's files as folders, and finding one by part of its name (brief, section 3)."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from heapq import nsmallest

from graphkit_core.explorer.words import split

STEP = 200  # rows a folder or a list shows, and "Show 200 more" adds
FOUND = 100  # rows a search shows
MAX_ENTRIES, MAX_SECONDS = 20_000, 2.0  # a search in a plain folder


@dataclass
class Folder:
    path: str
    name: str
    folders: dict[str, Folder] = field(default_factory=dict)
    files: list[str] = field(default_factory=list)  # names
    count: int | None = 0  # files in it and below; None: not known
    changed: int = 0
    cut: bool = False  # it holds more than was read


@dataclass(frozen=True)
class TreeRow:
    kind: str  # "folder", "file", "more"
    path: str
    label: str
    depth: int
    open: bool = False
    count: int | None = None
    changed: int = 0
    hidden: int = 0  # "more": rows not shown yet


def build(paths: Iterable[str], changed: Collection[str] = ()) -> Folder:
    top = Folder("", "")
    by_path = {"": top}

    def folder(path: str) -> Folder:
        if (found := by_path.get(path)) is None:
            name, above = split(path)
            found = by_path[path] = Folder(path, name)
            folder(above).folders[name] = found
        return found

    for path in paths:
        name, where = split(path)
        folder(where).files.append(name)
    changes: dict[str, int] = {}
    for path in changed:
        where = split(path)[1]
        changes[where] = changes.get(where, 0) + 1
    # below before above: a folder is made after the one it is in only by recursion, so by depth
    for path in sorted(by_path, key=lambda p: -p.count("/") if p else 1):
        f = by_path[path]
        f.files.sort(key=_order)
        f.folders = dict(sorted(f.folders.items(), key=lambda kv: _order(kv[0])))
        f.count = len(f.files) + sum(c.count for c in f.folders.values())
        f.changed = changes.get(path, 0) + sum(c.changed for c in f.folders.values())
    return top


def _order(name: str) -> tuple[str, str]:
    return name.casefold(), name


def chain(folder: Folder) -> Folder:
    """The last of a chain of folders with a single child each."""
    while len(folder.folders) == 1 and not folder.files and not folder.cut:
        folder = next(iter(folder.folders.values()))
    return folder


def rows(top: Folder, unfolded: Collection[str], limits: Mapping[str, int]) -> list[TreeRow]:
    """What is seen with these folders unfolded. ``limits``: rows a folder shows, if not STEP."""
    out: list[TreeRow] = []

    def add(folder: Folder, depth: int) -> None:
        left = limit = limits.get(folder.path, STEP)
        for f in list(folder.folders.values())[:limit]:
            last = chain(f)
            label = last.path[len(folder.path) :].lstrip("/")
            is_open = last.path in unfolded
            out.append(
                TreeRow("folder", last.path, label, depth, is_open, last.count, last.changed)
            )
            if is_open:
                add(last, depth + 1)
        left -= min(len(folder.folders), limit)
        for name in folder.files[:left]:
            path = f"{folder.path}/{name}" if folder.path else name
            out.append(TreeRow("file", path, name, depth))
        hidden = len(folder.folders) + len(folder.files) - limit
        if hidden > 0:
            out.append(TreeRow("more", folder.path, "", depth, hidden=hidden))

    add(top, 0)
    return out


# ---- a plain folder, read one level at a time -------------------------------------------------
def levels(root: str, unfolded: Collection[str]) -> Folder:
    """The top folder and the unfolded ones; links to folders are not followed."""

    def level(path: str, name: str) -> Folder:
        folder = Folder(path, name, count=None)
        try:
            with os.scandir(os.path.join(root, path)) as entries:
                for i, entry in enumerate(entries):
                    if i >= MAX_ENTRIES:
                        folder.cut = True
                        break
                    if entry.name == ".git":
                        continue
                    where = f"{path}/{entry.name}" if path else entry.name
                    if entry.is_dir(follow_symlinks=False):
                        folder.folders[entry.name] = Folder(where, entry.name, count=None, cut=True)
                    else:
                        folder.files.append(entry.name)
        except OSError:
            folder.cut = True
        folder.files.sort(key=_order)
        names = sorted(folder.folders, key=_order)
        folder.folders = {
            n: level(f.path, n) if (f := folder.folders[n]).path in unfolded else f for n in names
        }
        if path:
            folder.cut = True  # never one row with its only child: that one is not read yet
        return folder

    return level("", "")


def walk(root: str, entries: int = MAX_ENTRIES, seconds: float = MAX_SECONDS):
    """(every file below a plain folder, whether it stopped early), the nearest folders first."""
    out: list[str] = []
    seen, end, todo = 0, time.monotonic() + seconds, [""]
    while todo:
        path = todo.pop(0)
        try:
            with os.scandir(os.path.join(root, path)) as some:
                for entry in some:
                    seen += 1
                    if seen > entries or time.monotonic() > end:
                        return out, True
                    if entry.name == ".git":
                        continue
                    where = f"{path}/{entry.name}" if path else entry.name
                    if entry.is_dir(follow_symlinks=False):
                        todo.append(where)
                    else:
                        out.append(where)
        except OSError:
            continue
    return out, False


# ---- find by name -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Found:
    path: str
    name_mark: tuple[int, int] | None  # what matched, in the name
    folder_mark: tuple[int, int] | None


def find(paths: Sequence[str], text: str, limit: int = FOUND) -> tuple[list[Found], int]:
    """(the first matches, how many there are): names that begin with it, names that hold it, then
    paths that do."""
    text = text.strip()
    if not text:
        return [], 0
    match = re.compile(re.escape(text), re.IGNORECASE).search
    ranked: list[tuple[int, str, str]] = []
    for path in paths:
        if match(path) is not None:
            name = path[path.rfind("/") + 1 :]
            m = match(name)
            ranked.append((2 if m is None else int(m.start() > 0), name.casefold(), path))
    return [_found(path, match) for *_, path in nsmallest(limit, ranked)], len(ranked)


def _found(path: str, match: Callable[[str], re.Match | None]) -> Found:
    """What of the path to mark."""
    name, folder = split(path)
    if (m := match(name)) is not None:
        return Found(path, m.span(), None)
    a, b = match(path).span()
    at = len(folder) + 1 if folder else 0  # where the name begins
    in_name = (max(a, at) - at, b - at) if b > at else None
    return Found(path, in_name, (a, min(b, len(folder))))
