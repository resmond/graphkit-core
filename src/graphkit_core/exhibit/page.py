"""A code exhibit as a page: HTML made from data, for a simple page widget (no scripts, no styles
sheets to fetch; see qt-graphkit's ``docs/rendered-pages.md`` for what such a widget can do).

- Each line is one paragraph: an empty margin (room for the guide's pointer), the line's number,
  the code. Its number is also the paragraph's ``-qt-user-state``, so a host finds the line under
  the mouse without counting. A note is a paragraph of its own under its line, with that line's
  number negative.
- What can be clicked is a link ``ev:<kind>:<id>``: ``ev:line:1758``, ``ev:more:above``,
  ``ev:note:<id>/<action>``. ``event_of`` reads one back.
- **Nothing in the text is HTML.** Every character is escaped, and characters that would break a
  line or change the reading direction are shown as a replacement mark, one for one, so columns in
  the page and in the file stay the same.
- Shades are not in the page: a host draws them, so they change without making the page again
  (``SHADES`` has their colours, for a light and a dark page).
"""

from __future__ import annotations

import html
import textwrap
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache, lru_cache
from urllib.parse import quote, unquote

from pygments.lexers import get_lexer_by_name
from pygments.styles import get_style_by_name
from pygments.token import Token
from pygments.util import ClassNotFound

from graphkit_core.exhibit.model import DOUBT, EVIDENCE, FOCUS, Exhibit
from graphkit_core.node_text import language_of

MARGIN = 4  # characters left of the line numbers: the pointer's
GAP = 2  # characters between the number and the code
NOTE_WIDTH = 88  # characters: a note's lines are broken here, as the page does not wrap code
WHOLE = 8000  # a file up to this many lines is coloured from its start, so a comment or a string
# that opened above the part shown is known; of a longer one only the part shown is read


@dataclass(frozen=True)
class Colours:
    back: str
    text: str
    number: str
    link: str
    note_back: str
    note_text: str
    style: str  # Pygments'


LIGHT = Colours("#ffffff", "#1f2328", "#6e7781", "#0a58ca", "#eef4fb", "#24292f", "vs")
DARK = Colours("#1e1e22", "#dcdcdc", "#8b8b93", "#7ab7ff", "#2b3442", "#dfe6ee", "github-dark")
SHADES = {  # role -> (on a light page, on a dark one)
    EVIDENCE: ("#fff1b8", "#4a3f18"),
    DOUBT: ("#ffd9d2", "#5a2a26"),
    FOCUS: ("#d5e8ff", "#1f3f61"),
}


def colours(dark: bool) -> Colours:
    return DARK if dark else LIGHT


@dataclass(frozen=True)
class Note:
    """A note under a line (0: above the first one), with what can be done with it as links."""

    line: int
    id: str
    head: str
    text: str
    actions: Sequence[tuple[str, str]] = ()  # (action, label)
    replies: Sequence[tuple[str, str]] = ()  # (who and when, what)


@dataclass(frozen=True)
class Event:
    """What was clicked: ``kind`` (line, more, note), its ``id``, and an action on it."""

    kind: str
    id: str
    action: str = ""


def event_url(kind: str, ident: str, action: str = "") -> str:
    return f"ev:{kind}:{quote(str(ident), safe='')}" + (f"/{action}" if action else "")


def event_of(url: str) -> Event | None:
    """The event a link stands for; None for any other address (which is never opened)."""
    scheme, _, rest = url.partition(":")
    kind, sep, ident = rest.partition(":")
    if scheme != "ev" or not sep or not kind:
        return None
    ident, _, action = ident.partition("/")
    return Event(kind, unquote(ident), action)


def visible(text: str) -> str:
    """``text`` with one visible mark for each character that would break the line or hide what
    the line says (control characters, line separators, changes of direction)."""
    if text.isascii() and text.isprintable():
        return text
    return "".join(
        "�" if c != "\t" and unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp", "Cs") else c
        for c in text
    )


@lru_cache(maxsize=64)  # both sides of a change's files
def _tokens(content: tuple[str, ...], language: str) -> list[list[tuple[object, str]]]:
    """Each line's (token type, text) parts."""
    plain = [[(Token.Text, line)] for line in content]
    try:
        lexer = get_lexer_by_name(language, stripnl=False, stripall=False, ensurenl=False)
    except ClassNotFound:
        return plain
    rows: list[list[tuple[object, str]]] = [[]]
    for kind, value in lexer.get_tokens("\n".join(content)):
        for i, piece in enumerate(value.split("\n")):
            if i:
                rows.append([])
            if piece:
                rows[-1].append((kind, piece))
    same = len(rows) >= len(content) and all(
        "".join(v for _, v in row) == line for row, line in zip(rows, content, strict=False)
    )
    return rows if same else plain  # never show anything but the file's own text


def syntax(content: Sequence[str], file: str) -> list[list[tuple[object, str]]]:
    """Each line's (token type, text) parts, with what would not be seen made visible."""
    return _tokens(tuple(visible(line) for line in content), language_of(file) or "text")


def coloured(exhibit: Exhibit, style: str) -> list[str]:
    """The shown lines, escaped, each with its syntax colours."""
    first, last = exhibit.shown.first, exhibit.shown.last
    start, end = (1, len(exhibit.content)) if len(exhibit.content) <= WHOLE else (first, last)
    rows = syntax(exhibit.content[start - 1 : end], exhibit.origin.file)
    looks = _looks(style)
    out = []
    for n in range(first - start, last - start + 1):
        line = []
        for kind, value in rows[n]:
            css, text = looks(kind), html.escape(value)
            line.append(f'<span style="{css}">{text}</span>' if css else text)
        out.append("".join(line))
    return out


@lru_cache(maxsize=4)
def _looks(style: str):
    """``css(token type)`` for a Pygments style."""
    made = get_style_by_name(style)

    @cache
    def css(kind) -> str:
        s = made.style_for_token(kind)
        parts = [f"color:#{s['color']}"] if s["color"] else []
        parts += ["font-weight:bold"] if s["bold"] else []
        parts += ["font-style:italic"] if s["italic"] else []
        return ";".join(parts)

    return css


def number_width(exhibit: Exhibit) -> int:
    return max(len(str(exhibit.shown.last)), 4)


def code_column(exhibit: Exhibit) -> int:
    """How many characters stand before the code on every line."""
    return MARGIN + number_width(exhibit) + GAP


def note_rows(n: Note, width: int, link: str) -> list[str]:
    """A note's lines as HTML, broken at ``width`` characters: its head, its text, the answers,
    and what can be done with it, as links that look as ``link`` says."""
    rows: list[str] = []

    def said(text: str, bold: bool = False) -> None:
        for part in visible(text).splitlines() or [""]:
            for row in textwrap.wrap(part, width, replace_whitespace=False) or [""]:
                rows.append(f"<b>{html.escape(row)}</b>" if bold else html.escape(row))

    said(n.head, bold=True)
    for text in n.text.splitlines():
        said(text)
    for who, text in n.replies:
        said(who, bold=True)
        for part in text.splitlines():
            said(part)
    if n.actions:
        rows.append(
            "   ".join(
                f'<a href="{event_url("note", n.id, a)}" style="{link}">{html.escape(label)}</a>'
                for a, label in n.actions
            )
        )
    return rows


def code_page(
    exhibit: Exhibit, dark: bool = False, notes: Iterable[Note] = (), note_width: int = NOTE_WIDTH
) -> str:
    """The shown part as one HTML document. ``note_width``: the characters there is room for."""
    note_width = max(note_width, 20)
    c = colours(dark)
    by_line: dict[int, list[Note]] = {}
    for note in notes:
        by_line.setdefault(note.line, []).append(note)
    width, indent = number_width(exhibit), " " * code_column(exhibit)
    link = f'style="color:{c.link};text-decoration:none"'
    out = [f'<body bgcolor="{c.back}" style="color:{c.text}">']

    def paragraph(state: int, inner: str, extra: str = "") -> None:
        out.append(f'<p style="white-space:pre;margin:0;{extra}-qt-user-state:{state}">{inner}</p>')

    def more(way: str, n: int) -> None:
        if n:
            lines = "1 more line" if n == 1 else f"{n} more lines"
            paragraph(0, f'{indent}<a href="ev:more:{way}" {link}>Show more {way} ({lines})</a>')

    def note(n: Note) -> None:
        said = note_rows(n, note_width, f"color:{c.link};text-decoration:none")
        body = "<br/>".join(f"{indent}{row}" for row in said)
        paragraph(
            -n.line,
            f'<span style="color:{c.note_text}">{body}</span>',
            f"background-color:{c.note_back};",
        )

    for n in by_line.get(0, ()):
        note(n)
    more("above", exhibit.above)
    for n, code in enumerate(coloured(exhibit, c.style), exhibit.shown.first):
        number = (
            f'<a href="ev:line:{n}" style="color:{c.number};text-decoration:none">{n:>{width}}</a>'
        )
        paragraph(n, f"{' ' * MARGIN}{number}{' ' * GAP}{code}")
        for one in by_line.get(n, ()):
            note(one)
    more("below", exhibit.below)
    out.append("</body>")
    return "".join(out)
