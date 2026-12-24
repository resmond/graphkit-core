"""The start of a file, to look inside without opening it (brief, section 5)."""

from __future__ import annotations

import html
import os
from dataclasses import dataclass

from graphkit_core.exhibit.change_page import look as page_look
from graphkit_core.exhibit.model import Exhibit, Origin
from graphkit_core.exhibit.page import coloured, visible
from graphkit_core.exhibit.places import Lines
from graphkit_core.explorer import git as g
from graphkit_core.explorer.diff import blob, is_binary
from graphkit_core.explorer.git import Git, GitError
from graphkit_core.explorer.read import DELETED, DISK, INDEX, WORD, FileRow, before
from graphkit_core.explorer.words import shown, split
from graphkit_core.node_text import file_lines

MAX_LINES, MAX_BYTES = 400, 256 * 1024
MAX_LINE = 300  # characters


@dataclass(frozen=True)
class Look:
    row: FileRow
    title: str
    detail: str
    html: str = ""  # the text with its colours
    note: str = ""  # instead of it, or below it
    lines: int = 0


def size_words(n: int) -> str:
    if n < 1000:
        return f"{n} bytes"
    return f"{round(n / 1000)} KB" if n < 1_000_000 else f"{n / 1_000_000:.1f} MB"


def look_inside(git: Git, row: FileRow, dark: bool = True) -> Look:
    name, folder = split(row.path)
    what = WORD.get(row.letter, "")
    if row.revision not in (DISK, INDEX):
        what = f"commit {row.revision[:7]}"
    title, detail = shown(name), " · ".join(x for x in (shown(folder), what) if x)

    def only(note: str) -> Look:
        return Look(row, title, detail, note=note)

    if row.special:
        return only(f"A {row.special}: the panel does not go into it.")
    try:
        data, size = _start(git, row)
    except GitError as exc:
        if exc.refusal.kind == g.STOPPED:
            raise
        return only(exc.refusal.text)
    if data is None:
        return only("The file is not there any more.")
    if is_binary(data):
        return only(f"Binary file, {size_words(size)}")
    if not data:
        return only("The file is empty.")
    lines = file_lines(data)
    if size > len(data) and len(lines) > 1:
        lines.pop()  # cut in the middle
    some = [visible(x[:MAX_LINE]) for x in lines[:MAX_LINES]]
    cut = len(some) < len(lines) or size > len(data)
    note = f"The first {len(some)} lines." if cut else ""
    exhibit = Exhibit(Origin(name, 1, len(some), name), some, Lines(1, len(some)))
    style = page_look(dark).page.style
    text = "<br/>".join(coloured(exhibit, style)) if some else html.escape("")
    return Look(row, title, detail, text, note, len(some))


def _start(git: Git, row: FileRow) -> tuple[bytes | None, int]:
    """(the beginning of the file, its whole size)."""
    if row.revision == DISK and row.letter != DELETED:
        where = os.path.join(git.root, row.path)
        try:
            if os.path.islink(where):
                data = os.fsencode(os.readlink(where))
                return data, len(data)
            if not os.path.isfile(where):
                return None, 0
            with open(where, "rb") as f:
                return f.read(MAX_BYTES), os.path.getsize(where)
        except OSError:
            return None, 0
    revision = row.revision
    if row.letter == DELETED:  # its text before it was deleted
        revision = "HEAD" if row.revision in (DISK, INDEX) else before(git, row.revision)
    name = f":{row.path}" if revision == INDEX else f"{revision}:{row.path}"
    size = int(git.said("cat-file", "-s", name) or 0)
    if size > 50_000_000:
        raise g.refuse(g.TOO_LARGE)
    data = blob(git, revision, row.path, 50_000_000)
    return (None, 0) if data is None else (data[:MAX_BYTES], size)
