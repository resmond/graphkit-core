"""A proposed change as an exhibit (decision D45): what git's diff says between two commits, as one
list of rows, the way a review page of a git host shows it.

``read_change`` asks git (nothing is fetched, checked out or written) and gives a ``Change``: its
files, and ``rows``, one flat list. Each file has a row of its own, then every line of it, the same
ones too, so a part that is not shown is only left out of the page and never asked for again. A row
keeps its number, so the page, the pointer, a selection and a click work as they do on code, where
the number is a line's.

People and agents never see that number. **A place** names the file, the side and the lines:
``src/a.h;new=49``, ``src/a.h;old=49-50``, ``src/a.h;new=49;text=word``, or ``src/a.h`` for the file
itself. ``old`` is the version before the change, ``new`` the one after it.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property

from graphkit_core.exhibit.model import Exhibit, ExhibitError, Origin
from graphkit_core.exhibit.places import Lines, PlaceError, find_word, line
from graphkit_core.node_text import Git

CHANGE = "change"
OLD, NEW = "old", "new"
FILE, SAME, ADDED, REMOVED, NOTE = "file", "same", "added", "removed", "note"  # a row's kind
SIGNS = {SAME: " ", ADDED: "+", REMOVED: "-", NOTE: "\\", FILE: ""}
NO_END = "No newline at end of file"
CONTEXT = 3  # lines around a change, as git and the git hosts show them
STEP = 20  # lines one "show more" adds
LARGE = 800  # rows: a file with a larger change starts folded
MAX_BYTES = 8_000_000  # of a diff: a larger one is not for reading here
MAX_WORDS = 400  # characters: a longer line has no changed words marked
ALIKE = 0.35  # how much of two lines has to be the same before their changed words say something
STATUS = {"A": "new file", "D": "deleted", "R": "renamed", "C": "copied", "T": "type changed"}

_PLACE = re.compile(
    r"^(?P<path>.+?);(?P<side>old|new)=(?P<first>[1-9]\d{0,8})(?:-(?P<last>[1-9]\d{0,8}))?"
    r"(?:;text=(?P<text>.+))?$"
)
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")
FORMS = "src/a.h;new=12, src/a.h;old=12-15, src/a.h;new=12;text=word or src/a.h"


@dataclass(frozen=True)
class ChangePlace:
    """Lines of one side of a file; with ``side`` "", the file itself."""

    path: str
    side: str = ""
    first: int = 0
    last: int = 0
    text: str = ""

    def __str__(self) -> str:
        if not self.side:
            return self.path
        span = f"{self.first}" if self.first == self.last else f"{self.first}-{self.last}"
        return f"{self.path};{self.side}={span}" + (f";text={self.text}" if self.text else "")

    @property
    def words(self) -> str:
        """For people: ``line 49``, ``old lines 49 to 50``. The file's name is left to the host."""
        if not self.side:
            return self.path
        old = "old " if self.side == OLD else ""
        if self.first == self.last:
            where = f"{old}line {self.first}"
        else:
            where = f"{old}lines {self.first} to {self.last}"
        return f'"{self.text}" on {where}' if self.text else where


def parse_change_place(text: str) -> ChangePlace:
    """A place from its text; PlaceError says which forms there are."""
    text = text.strip() if ";text=" not in text else text.lstrip()
    if not text:
        raise PlaceError(f"an empty place: write {FORMS}")
    if (m := _PLACE.match(text)) is None:
        if re.search(r";(old|new|lines|text)=", text):
            raise PlaceError(f"{text!r} is not a place in a change: write {FORMS}")
        return ChangePlace(text)
    first, last = int(m["first"]), int(m["last"] or m["first"])
    if last < first:
        raise PlaceError(f"lines {first}-{last}: first before last")
    return ChangePlace(m["path"], m["side"], first, last, m["text"] or "")


@dataclass(frozen=True)
class Row:
    kind: str
    file: int  # which of the change's files
    text: str = ""
    old: int = 0  # its line before the change (0: none)
    new: int = 0
    words: tuple[tuple[int, int], ...] = ()  # columns that changed inside the line


@dataclass(frozen=True)
class Hunk:
    """A part that changed, with a few lines around it: rows ``first`` to ``last``."""

    first: int
    last: int
    heading: str  # what git found to stand above it: a function, a class


@dataclass(frozen=True)
class FileChange:
    path: str
    old_path: str
    status: str = ""  # a word of STATUS, "" for a plain change
    added: int = 0
    removed: int = 0
    binary: bool = False
    mode: str = ""  # "100644 \u2192 100755", when that changed
    row: int = 1  # its own row
    last: int = 1  # its last line's row
    hunks: tuple[Hunk, ...] = ()
    old_lines: Sequence[str] | None = field(default=None, repr=False)
    new_lines: Sequence[str] | None = field(default=None, repr=False)

    def lines(self, side: str) -> Sequence[str] | None:
        return self.old_lines if side == OLD else self.new_lines

    def name(self, side: str) -> str:
        return self.old_path if side == OLD else self.path

    @property
    def title(self) -> str:
        return f"{self.old_path} → {self.path}" if self.old_path != self.path else self.path


@dataclass(frozen=True)
class Change:
    base: str  # full commit names
    head: str
    files: tuple[FileChange, ...]
    rows: tuple[Row, ...] = field(repr=False)
    fingerprint: str = ""

    @property
    def added(self) -> int:
        return sum(f.added for f in self.files)

    @property
    def removed(self) -> int:
        return sum(f.removed for f in self.files)

    @property
    def size(self) -> str:
        n = len(self.files)
        return f"{n} file{'' if n == 1 else 's'} changed, +{self.added} −{self.removed}"

    @cached_property
    def _at(self) -> dict[tuple[int, str, int], int]:
        """(file, side, line) -> its row."""
        found = {}
        for n, r in enumerate(self.rows, 1):
            if r.old:
                found[r.file, OLD, r.old] = n
            if r.new:
                found[r.file, NEW, r.new] = n
        return found

    def file(self, path: str) -> int:
        """Which file ``path`` is, by its name now or before; PlaceError if it is not here."""
        for same in (
            lambda f: f.path == path,
            lambda f: f.old_path == path,
            lambda f: f.path.endswith("/" + path),
        ):
            found = [i for i, f in enumerate(self.files) if same(f)]
            if len(found) == 1:
                return found[0]
        raise PlaceError(f"{path} is not a file of this change")

    def row(self, file: int, side: str, n: int) -> int:
        """The row of a line; 0 when there is none."""
        return self._at.get((file, side, n), 0)

    def rows_of(self, place: ChangePlace) -> Lines:
        """A place as rows (PlaceError: it is not in the change)."""
        i = self.file(place.path)
        if not place.side:
            return line(self.files[i].row)
        ends = [self.row(i, place.side, n) for n in (place.first, place.last)]
        if not all(ends):
            f = self.files[i]
            lines = f.lines(place.side)
            if lines is None:
                why = "is not there on that side" if not f.binary else "is a binary file"
                raise PlaceError(f"{place.words}: {f.name(place.side)} {why}")
            raise PlaceError(f"{place.words}: {f.name(place.side)} has {len(lines)} lines there")
        return Lines(*ends, place.text)

    def place_of(self, rows: Lines) -> ChangePlace:
        """Rows as a place: on the new side, or on the old one where all of them are removed."""
        some = [r for r in self.rows[rows.first - 1 : rows.last] if r.old or r.new]
        i = some[0].file if some else self.rows[rows.first - 1].file
        some = [r for r in some if r.file == i]
        path = self.files[i].path
        if not some:
            return ChangePlace(path)
        side = NEW if any(r.new for r in some) else OLD
        numbers = [n for r in some if (n := r.new if side == NEW else r.old)]
        return ChangePlace(path, side, numbers[0], numbers[-1], rows.text)

    def place_of_file(self, i: int) -> ChangePlace:
        return ChangePlace(self.files[i].path)

    def side_rows(self, place: ChangePlace) -> list[int]:
        """Only the rows that have a line on the place's side."""
        rows = self.rows_of(place)
        if not place.side:
            return [rows.first]
        some = range(rows.first, rows.last + 1)
        return [n for n in some if getattr(self.rows[n - 1], place.side)]


# ---- reading it from git ----------------------------------------------------------------------
def resolve(git: Git, commit: str) -> str:
    """A commit's full name (ExhibitError: it is not in the checkout, and nothing is fetched)."""
    out = git.ask("rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^{{commit}}")
    if not commit or out is None:
        raise ExhibitError(f"the commit {commit or '(none)'} is not in the checkout")
    return out.decode().strip()


def read_change(git: Git, base: str, head: str) -> Change:
    """``base..head``. The options are said out loud, so nobody's own git settings change it."""
    base, head = resolve(git, base), resolve(git, head)
    names, patch = (git.ask(*q) for q in questions(base, head))
    if names is None or patch is None:
        raise ExhibitError(f"git could not compare {base[:10]} with {head[:10]}")
    return change_of(
        names, patch, lambda f: git.lines(base, f), lambda f: git.lines(head, f), base, head
    )


def questions(*sides: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """What git is asked about two ``sides`` (as ``git diff`` takes them): the files, the diff."""
    common = ("-M", "-O/dev/null", "--no-ext-diff", "--no-textconv", "--submodule=short")
    return ("diff", "--name-status", "-z", *common, *sides), (
        "diff",
        "--no-color",
        "--full-index",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--diff-algorithm=myers",
        "--inter-hunk-context=0",
        f"-U{CONTEXT}",
        *common,
        *sides,
    )


def change_of(
    names: bytes,
    patch: bytes,
    lines_before: Callable[[str], list[str] | None],
    lines_after: Callable[[str], list[str] | None],
    base: str,
    head: str,
) -> Change:
    """The change in git's two answers. ``lines_before`` and ``lines_after`` give a file's lines on
    each side, which need not be commits; ``base`` and ``head`` say what the sides are."""
    if len(patch) > MAX_BYTES:
        raise ExhibitError(f"the change is too large to read here ({len(patch) // 10**6} MB)")
    files = _names(names.decode("utf-8", "replace"))
    parts = _parts(patch.decode("utf-8", "replace"))
    if len(files) != len(parts):
        raise ExhibitError("git's list of files and its diff do not agree")
    if not files:
        raise ExhibitError("the two commits hold the same files: nothing is changed")
    made: list[FileChange] = []
    rows: list[Row] = []
    for (status, old, new), part in zip(files, parts, strict=True):
        before = lines_before(old) if status != "A" and not part.binary else None
        after = lines_after(new) if status != "D" and not part.binary else None
        made.append(_file(len(made), STATUS.get(status, ""), old, new, part, before, after, rows))
    said = "\n".join(
        [
            *(
                f"{f.status} {f.old_path} {f.path} {p.marks}"
                for f, p in zip(made, parts, strict=True)
            ),
            *(f"{r.kind} {r.old} {r.new} {r.text}" for r in rows if r.kind in (ADDED, REMOVED)),
        ]
    )
    stamp = hashlib.sha256(said.encode("utf-8", "replace")).hexdigest()[:16]
    return Change(base, head, tuple(made), tuple(rows), stamp)


def _names(text: str) -> list[tuple[str, str, str]]:
    """(status letter, path before, path after) of each file."""
    parts, out = text.split("\0"), []
    while parts and parts[0]:
        status = parts.pop(0)[0]
        old = parts.pop(0)
        out.append((status, old, parts.pop(0) if status in "RC" else old))
    return out


@dataclass
class _Hunk:
    old: int
    new: int
    heading: str
    lines: list[tuple[str, str]]  # (sign, text)


@dataclass
class _Part:
    hunks: list[_Hunk]
    binary: bool = False
    marks: str = ""  # git's own names of the contents, and its modes
    modes: tuple[str, ...] = ()


def _parts(patch: str) -> list[_Part]:
    """The diff of each file. Lines are counted as each hunk's heading says, so a changed line
    that looks like a heading is still a line."""
    parts: list[_Part] = []
    lines, at = patch.split("\n"), 0
    while at < len(lines):
        text = lines[at]
        at += 1
        if text.startswith("diff --git "):
            parts.append(_Part([]))
        elif not parts:
            continue
        elif text.startswith(("Binary files ", "GIT binary patch")):
            parts[-1].binary = True
        elif text.startswith(("index ", "old mode ", "new mode ")):
            parts[-1].marks += text
            if "mode" in text:
                parts[-1].modes += (text.split()[-1],)
        elif (m := _HUNK.match(text)) is not None:
            old, new = int(m[2] or 1), int(m[4] or 1)
            hunk = _Hunk(int(m[1]), int(m[3]), m[5], [])
            while at < len(lines) and (old > 0 or new > 0 or lines[at].startswith("\\")):
                sign, text = lines[at][:1] or " ", lines[at][1:]
                at += 1
                hunk.lines.append((sign, text))
                old -= sign in " -"
                new -= sign in " +"
            parts[-1].hunks.append(hunk)
    return parts


def _file(
    i: int,
    status: str,
    old: str,
    new: str,
    part: _Part,
    before: list[str] | None,
    after: list[str] | None,
    rows: list[Row],
) -> FileChange:
    """Adds a file's rows; the lines between its hunks come from the file itself."""
    rows.append(Row(FILE, i, new))
    own = len(rows)
    known = after if after is not None else before
    a = b = 1  # the next line of each side

    def same_until(new_line: int) -> None:
        nonlocal a, b
        while after is not None and before is not None and b < new_line:
            rows.append(Row(SAME, i, after[b - 1], a, b))
            a, b = a + 1, b + 1

    hunks, added, removed = [], 0, 0
    for h in part.hunks:
        # an empty side is counted from the line before it
        starts = [sign for sign, _ in h.lines]
        same_until(h.new if any(s in " +" for s in starts) else h.new + 1)
        a = h.old if any(s in " -" for s in starts) else h.old + 1
        b = h.new if any(s in " +" for s in starts) else h.new + 1
        first = len(rows) + 1
        for sign, text in h.lines:
            text = text.removesuffix("\r")
            if sign == "\\":
                rows.append(Row(NOTE, i, NO_END))
            elif sign == "+":
                rows.append(Row(ADDED, i, text, 0, b))
                b, added = b + 1, added + 1
            elif sign == "-":
                rows.append(Row(REMOVED, i, text, a, 0))
                a, removed = a + 1, removed + 1
            else:
                rows.append(Row(SAME, i, text, a, b))
                a, b = a + 1, b + 1
        _mark_words(rows, first - 1)
        hunks.append(Hunk(first, len(rows), h.heading))
    if known is not None and before is not None and after is not None:
        same_until(len(after) + 1)
    return FileChange(
        new,
        old,
        status,
        added,
        removed,
        part.binary,
        " \u2192 ".join(part.modes),
        own,
        len(rows),
        tuple(hunks),
        before,
        after,
    )


def _mark_words(rows: list[Row], start: int) -> None:
    """The words that changed, in each removed line and the added one that took its place."""
    at = start
    while at < len(rows):
        gone = at
        while gone < len(rows) and rows[gone].kind in (REMOVED, NOTE):
            gone += 1
        come = gone
        while come < len(rows) and rows[come].kind in (ADDED, NOTE):
            come += 1
        before = [n for n in range(at, gone) if rows[n].kind == REMOVED]
        after = [n for n in range(gone, come) if rows[n].kind == ADDED]
        for a, b in zip(before, after, strict=False):
            one, two = changed_words(rows[a].text, rows[b].text)
            rows[a], rows[b] = replace(rows[a], words=one), replace(rows[b], words=two)
        at = max(come, at + 1)


def changed_words(old: str, new: str) -> tuple[tuple[tuple[int, int], ...], ...]:
    """The columns that differ in two versions of a line, by whole words; nothing for lines that
    have too little in common, where every word would be marked."""
    if old == new or max(len(old), len(new)) > MAX_WORDS:
        return (), ()
    a, b = (re.findall(r"\w+|\s+|[^\w\s]", text) for text in (old, new))
    match = difflib.SequenceMatcher(None, a, b, autojunk=False)
    same = sum(len(t) for m in match.get_matching_blocks() for t in a[m.a : m.a + m.size])
    if 2 * same < ALIKE * (len(old) + len(new)):
        return _middles(old, new)
    out: tuple[list, list] = ([], [])
    for what, a1, a2, b1, b2 in match.get_opcodes():
        if what == "equal":
            continue
        for found, words, first, last in ((out[0], a, a1, a2), (out[1], b, b1, b2)):
            start = len("".join(words[:first]))
            end = start + len("".join(words[first:last]))
            if end == start:
                continue
            if found and not "".join(words)[found[-1][1] : start].strip():  # only a space between
                found[-1] = (found[-1][0], end)
            else:
                found.append((start, end))
    return tuple(out[0]), tuple(out[1])


def _middles(old: str, new: str) -> tuple[tuple[tuple[int, int], ...], ...]:
    """What stands between the same beginning and the same end (``HEADER()`` and
    ``HEADER_WITH_OVERRIDE()``), where that is most of the line."""
    short = min(len(old), len(new))
    head = next((i for i in range(short) if old[i] != new[i]), short)
    tail = next((i for i in range(short - head) if old[-1 - i] != new[-1 - i]), short - head)
    if not short or head + tail < 0.6 * short:
        return (), ()
    return tuple(
        ((head, len(text) - tail),) if len(text) - tail > head else () for text in (old, new)
    )


# ---- the exhibit ------------------------------------------------------------------------------
@dataclass(frozen=True)
class Mark:
    """Evidence or doubt about some lines, drawn as a bar in the margin with its word: red and
    green, and their other set, only ever mean removed and added."""

    rows: tuple[int, ...]
    role: str
    word: str  # "Evidence 1"


@dataclass(frozen=True)
class ChangeExhibit(Exhibit):
    """A change, with the parts of it that are on the page: its hunks, what was asked for with
    "show more", and no more than its own row of a file that is folded."""

    change: Change = None
    name: str = ""  # the review file's, which its comments keep
    parts: tuple[Lines, ...] = ()  # in order, never touching
    viewed: frozenset[int] = frozenset()
    folded: frozenset[int] = frozenset()
    marks: tuple[Mark, ...] = ()

    @property
    def fingerprint(self) -> str:
        return self.change.fingerprint

    # ---- places, in words people and agents use --------------------------------------------
    def parse(self, text: str) -> Lines:
        return self.check(self.change.rows_of(parse_change_place(text)))

    def write(self, place: Lines) -> str:
        return str(self.change.place_of(place))

    def words(self, place: Lines) -> str:
        return self.change.place_of(place).words

    def check(self, place: Lines) -> Lines:
        if place.last > len(self.content):
            raise PlaceError("that is not in this change")
        if not place.text:
            return place
        if (found := find_word(self.content, place)) is None:
            raise PlaceError(f"{place.text!r} is not on {self.words(replace(place, text=''))}")
        return Lines(found[0], found[0], place.text)

    # ---- what is on the page ---------------------------------------------------------------
    def on_page(self, n: int) -> bool:
        row = self.change.rows[n - 1]
        return row.kind == FILE or (row.file not in self.folded and any(n in p for p in self.parts))

    def with_rows(self, first: int, last: int) -> ChangeExhibit:
        """The same, with these rows too."""
        some = sorted([*self.parts, Lines(first, last)])
        out: list[Lines] = []
        for p in some:
            if out and p.first <= out[-1].last + 1:
                out[-1] = Lines(out[-1].first, max(out[-1].last, p.last))
            else:
                out.append(Lines(p.first, p.last))
        return replace(self, parts=tuple(out))

    def including(self, place: Lines) -> ChangeExhibit:
        row = self.change.rows[place.first - 1]
        if row.kind == FILE or all(map(self.on_page, (place.first, place.last))):
            return self
        f = self.change.files[row.file]
        wide = max(place.first - CONTEXT, f.row + 1), min(place.last + CONTEXT, f.last)
        return replace(self, folded=self.folded - {row.file}).with_rows(*wide)

    def fold(self, file: int, on: bool) -> ChangeExhibit:
        return replace(self, folded=self.folded | {file} if on else self.folded - {file})

    def view(self, file: int, on: bool) -> ChangeExhibit:
        """The person has viewed a file: it folds. Taken back, it opens."""
        viewed = self.viewed | {file} if on else self.viewed - {file}
        return replace(self.fold(file, on), viewed=viewed)

    def marked(self, marks: Sequence[Mark]) -> ChangeExhibit:
        return replace(self, marks=tuple(marks))


def change_exhibit(change: Change, name: str, title: str, project: str = "") -> ChangeExhibit:
    rows = [r.text for r in change.rows]
    origin = Origin(change.size, 1, len(rows), title, project, change.head)
    large = (i for i, f in enumerate(change.files) if sum(_size(h) for h in f.hunks) > LARGE)
    return ChangeExhibit(
        origin,
        rows,
        Lines(1, len(rows)),
        kind=CHANGE,
        change=change,
        name=name,
        parts=tuple(Lines(h.first, h.last) for f in change.files for h in f.hunks),
        folded=frozenset(large),
    )


def _size(hunk: Hunk) -> int:
    return hunk.last - hunk.first + 1


__all__ = [
    "Change",
    "ChangeExhibit",
    "ChangePlace",
    "FileChange",
    "Mark",
    "change_exhibit",
    "parse_change_place",
    "read_change",
]
