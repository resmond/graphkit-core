"""A change as a page: one column, old and new line numbers, a sign before every changed line, as
on the review pages people know. See ``page`` for how such a page is made and what its links are.

- Each row of the change is a paragraph whose ``-qt-user-state`` is the row's number, so it stays
  the same when more lines come into view. The strips between the parts have none.
- **Red and green only ever mean removed and added** (or the two colours of the colour-blind set),
  and never alone: the sign is always there. Evidence and doubt are bars in the margin with their
  word, drawn by the host (``MARKS``).
- Links: ``ev:line:<row>``, ``ev:rows:<first>-<last>`` (show these too), ``ev:fold:<file>``,
  ``ev:viewed:<file>`` and a comment's ``ev:note:<id>/<action>``.
"""

from __future__ import annotations

import html
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from graphkit_core.exhibit.change import (
    ADDED,
    NEW,
    NOTE,
    OLD,
    REMOVED,
    SIGNS,
    STEP,
    ChangeExhibit,
    FileChange,
)
from graphkit_core.exhibit.model import DOUBT, EVIDENCE
from graphkit_core.exhibit.page import (
    MARGIN,
    NOTE_WIDTH,
    WHOLE,
    Colours,
    Note,
    note_rows,
    syntax,
    visible,
)
from graphkit_core.syntax_lib import Token

STANDARD, COLOUR_BLIND = "standard", "colour-blind"
SETS = (STANDARD, COLOUR_BLIND)
MAX_TEXT = 2000  # characters of one line on the page


def blend(colour: str, back: str) -> str:
    """``#rrggbbaa`` laid over ``back`` (a page takes no transparent colour)."""
    if len(colour) == 7:
        return colour
    share = int(colour[7:9], 16) / 255
    over, under = ([int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in (colour, back))
    return "#" + "".join(
        f"{round(o * share + u * (1 - share)):02x}" for o, u in zip(over, under, strict=True)
    )


@dataclass(frozen=True)
class Look:
    """A page's colours. ``added`` and ``removed``: the line, its number, the changed words."""

    page: Colours
    strip: str  # between the parts of a file
    strip_text: str
    head: str  # a file's own row
    added: tuple[str, str, str]
    removed: tuple[str, str, str]
    plus: str  # the words "+3" and "-1"
    minus: str


# syntax without red or green, which say something else here: (dark, light)
_SYNTAX = (
    (Token.Comment.Preproc, "#79c0ff", "#0550ae"),
    (Token.Comment, "#9198a1", "#59636e"),
    (Token.Keyword, "#79c0ff", "#0550ae"),
    (Token.Literal.String, "#a5d6ff", "#0a3069"),
    (Token.Literal.Number, "#79c0ff", "#0550ae"),
)
MAX_HEADING = 64  # characters of what stands above a part

_DARK = Colours("#0d1117", "#f0f6fc", "#9198a1", "#4493f8", "#1c2333", "#f0f6fc", "github-dark")
_LIGHT = Colours("#ffffff", "#1f2328", "#59636e", "#0969da", "#f3f0ff", "#1f2328", "vs")
# GitHub's own colours (Primer 11.10), for the lines, the numbers and the words
_SETS = {
    (True, STANDARD): (
        ("#2ea04326", "#3fb9504d", "#2ea04366"),
        ("#f851491a", "#f851494d", "#f8514966"),
        ("#3fb950", "#f85149"),
    ),
    (False, STANDARD): (
        ("#dafbe1", "#aceebb", "#aceebb"),
        ("#ffebe9", "#ffcecb", "#ffcecb"),
        ("#1a7f37", "#d1242f"),
    ),
    (True, COLOUR_BLIND): (
        ("#388bfd26", "#58a6ff4d", "#388bfd66"),
        ("#db6d2826", "#db6d284d", "#db6d2866"),
        ("#58a6ff", "#db6d28"),
    ),
    (False, COLOUR_BLIND): (
        ("#ddf4ff", "#b6e3ff", "#b6e3ff"),
        ("#fff1e5", "#ffd8b5", "#ffd8b5"),
        ("#0969da", "#bc4c00"),
    ),
}
# role -> (on a light page, on a dark one): none is a colour of removed or added lines
MARKS = {EVIDENCE: ("#8250df", "#ab7df8"), DOUBT: ("#7d5a00", "#e3c14a")}


@lru_cache(maxsize=4)
def look(dark: bool, colours: str = STANDARD) -> Look:
    page = _DARK if dark else _LIGHT
    plus, minus, words = _SETS[dark, colours if colours in SETS else STANDARD]
    return Look(
        page,
        blend("#388bfd1a", page.back) if dark else "#ddf4ff",
        page.number,
        "#151b23" if dark else "#f6f8fa",
        tuple(blend(c, page.back) for c in plus),
        tuple(blend(c, page.back) for c in minus),
        *words,
    )


def number_width(exhibit: ChangeExhibit) -> int:
    most = max((max(r.old, r.new) for r in exhibit.change.rows), default=0)
    return max(len(str(most)), 3)


def change_column(exhibit: ChangeExhibit) -> int:
    """How many characters stand before the code on every line."""
    return MARGIN + 2 * number_width(exhibit) + 6


def change_page(
    exhibit: ChangeExhibit,
    dark: bool = False,
    colours: str = STANDARD,
    notes: Iterable[Note] = (),
    note_width: int = NOTE_WIDTH,
) -> str:
    """The parts of the change that are shown, as one HTML document."""
    c = look(dark, colours)
    change, p = exhibit.change, c.page
    width, column = number_width(exhibit), change_column(exhibit)
    margin, gap = " " * MARGIN, " " * (column - MARGIN)
    note_width = max(min(note_width, NOTE_WIDTH + 12), 20)
    link = f"color:{p.link};text-decoration:none"
    by_row: dict[int, list[Note]] = {}
    for n in notes:
        by_row.setdefault(n.line, []).append(n)
    out = [f'<body bgcolor="{p.back}" style="color:{p.text}">']
    blank = f'<span style="background-color:{p.back}">{margin}</span>'

    def paragraph(state: int, inner: str, back: str = "", extra: str = "") -> None:
        colour = f"background-color:{back};" if back else ""
        out.append(
            f'<p style="white-space:pre;margin:0;{extra}{colour}-qt-user-state:{state}">{inner}</p>'
        )

    def say(text: str) -> None:
        paragraph(0, f'{margin}{gap}<span style="color:{p.number}">{html.escape(text)}</span>')

    def head(i: int, f: FileChange) -> None:
        closed, seen = i in exhibit.folded, i in exhibit.viewed
        arrow = "▸" if closed else "▾"
        pad = " " * (column - 2)
        name = html.escape(visible(f.path))
        said = []
        if f.old_path != f.path:
            said.append(f"{f.status} from {f.old_path}")
        elif f.status:
            said.append(f.status)
        if f.binary:
            said.append("binary")
        if f.mode:
            said.append(f"mode {f.mode}")
        words = html.escape(visible(f"  {', '.join(said)}")) if said else ""
        counts = (
            f'  <span style="color:{c.plus}">+{f.added}</span>'
            f' <span style="color:{c.minus}">−{f.removed}</span>'
        )
        box = "☑" if seen else "☐"
        paragraph(
            f.row,
            f'{pad}<a href="ev:fold:{i}" style="color:{p.number};text-decoration:none">{arrow}</a> '
            f'<b>{name}</b><span style="color:{p.number}">{words}</span>{counts}'
            f'    <a href="ev:viewed:{i}" style="{link}">{box} Viewed</a>',
            c.head,
            "margin-top:14px;" if i else "",
        )

    def strip(first: int, last: int, above: bool, below: bool, heading: str) -> None:
        """What stands between two parts: ways to show rows ``first`` to ``last`` (none, when
        ``last`` is smaller), and the heading of the part under it. ``above``, ``below``: whether
        something of the file is on the page there."""
        n = last - first + 1
        ways = []
        if n > 0:
            lines = f"{n} line{'' if n == 1 else 's'}"
            if n > STEP and above:
                ways.append((f"↓ {STEP} more", first, first + STEP - 1))
            if n > STEP and below:
                ways.append((f"↑ {STEP} more", last - STEP + 1, last))
            ways.append((f"Show {lines}" if n <= STEP else f"All {lines}", first, last))
        said = "   ".join(
            f'<a href="ev:rows:{a}-{b}" style="{link}">{text}</a>' for text, a, b in ways
        )
        words = html.escape(visible(heading))
        join = "   " if said and words else ""
        paragraph(
            0,
            f'{blank}{gap}{said}{join}<span style="color:{c.strip_text}">{words}</span>',
            c.strip,
        )

    for i, f in enumerate(change.files):
        head(i, f)  # its own row
        for n in by_row.get(f.row, ()):
            _note(paragraph, n, f"{margin}{gap}", note_width, link, p)
        if i in exhibit.folded:
            continue
        if f.binary:
            say("A binary file: its content is not shown.")
            continue
        if not f.hunks:
            say("Its content is the same." if f.last == f.row else "Only its name changed.")
        parts = [q for q in exhibit.parts if f.row < q.first <= f.last]
        coloured = _Coloured(f, dark)
        at = f.row + 1  # the first row that is not on the page yet
        for q in parts:
            heading = _heading(exhibit, f, q.first)
            if q.first > at or heading:
                strip(at, q.first - 1, at > f.row + 1, True, heading)
            for n in range(q.first, q.last + 1):
                r = change.rows[n - 1]
                line, number, word = {ADDED: c.added, REMOVED: c.removed}.get(r.kind, ("", "", ""))
                if r.kind == NOTE:
                    paragraph(n, f'{margin}{gap}<span style="color:{p.number}">{r.text}</span>')
                    continue
                cells = f" {r.old or '':>{width}} {r.new or '':>{width}} "
                ink = p.text if r.kind in (ADDED, REMOVED) else p.number
                under = f"background-color:{number};" if number else ""
                paragraph(
                    n,
                    f'{blank}<a href="ev:line:{n}" style="color:{ink};{under}'
                    f'text-decoration:none">{cells}</a>'
                    f" {SIGNS[r.kind]} "
                    f"{coloured.row(r, word)}",
                    line,
                )
                for note in by_row.get(n, ()):
                    _note(paragraph, note, f"{margin}{gap}", note_width, link, p)
            at = q.last + 1
        if at <= f.last and f.hunks:
            strip(at, f.last, True, False, "")
    out.append("</body>")
    return "".join(out)


def _note(paragraph, n: Note, indent: str, width: int, link: str, c: Colours) -> None:
    body = "<br/>".join(f"{indent}{row}" for row in note_rows(n, width, link))
    paragraph(-n.line, f'<span style="color:{c.note_text}">{body}</span>', c.note_back)


def _heading(exhibit: ChangeExhibit, f: FileChange, first: int) -> str:
    """``@@ -46,7 +46,7 @@ class ...`` for the part that begins at row ``first``, counted anew, as
    the part may have grown. Nothing over the first line of a file."""
    part = next(p for p in exhibit.parts if p.first == first)
    rows = exhibit.change.rows[part.first - 1 : part.last]
    sides = []
    for side in (OLD, NEW):
        numbers = [n for r in rows if (n := getattr(r, side))]
        sides.append(f"{numbers[0] if numbers else 0},{len(numbers)}")
    found = next((h.heading for h in f.hunks if h.first == first), "").strip()
    if len(found) > MAX_HEADING:
        found = found[:MAX_HEADING].rstrip() + "\u2026"
    return f"@@ -{sides[0]} +{sides[1]} @@ {found}".rstrip()


class _Coloured:
    """The code of a file's rows with its syntax colours, each side read as a whole."""

    def __init__(self, f: FileChange, dark: bool) -> None:
        self.dark = dark
        self.sides = {}
        for side in (OLD, NEW):
            lines = f.lines(side)
            if lines is not None and len(lines) <= WHOLE:
                self.sides[side] = syntax(lines, f.name(side))

    def css(self, kind) -> str:
        for token, on_dark, on_light in _SYNTAX:
            if kind in token:
                return f"color:{on_dark if self.dark else on_light}"
        return ""

    def row(self, r, word: str) -> str:
        side, n = (NEW, r.new) if r.new else (OLD, r.old)
        rows = self.sides.get(side)
        text = visible(r.text)
        parts: Sequence[tuple[object, str]] = [(None, text)]
        if rows is not None and n <= len(rows) and "".join(v for _, v in rows[n - 1]) == text:
            parts = rows[n - 1]
        out, at = [], 0
        for kind, value in parts:
            css = self.css(kind) if kind is not None else ""
            for start, end, changed in _cut(at, at + len(value), r.words):
                if start >= MAX_TEXT:
                    break
                piece = html.escape(value[start - at : end - at])
                style = css + (f";background-color:{word}" if changed and word else "")
                out.append(f'<span style="{style.strip(";")}">{piece}</span>' if style else piece)
            at += len(value)
        if len(text) > MAX_TEXT:
            out.append(" … (a long line, cut here)")
        return "".join(out)


def _cut(start: int, end: int, words: Sequence[tuple[int, int]]) -> list[tuple[int, int, bool]]:
    """``start`` to ``end`` in pieces, each inside a changed word or outside all of them."""
    out, at = [], start
    for a, b in words:
        a, b = max(a, at), min(b, end)
        if a >= b:
            continue
        if a > at:
            out.append((at, a, False))
        out.append((a, b, True))
        at = b
    if at < end:
        out.append((at, end, False))
    return out


__all__ = ["COLOUR_BLIND", "MARKS", "SETS", "STANDARD", "change_column", "change_page", "look"]
