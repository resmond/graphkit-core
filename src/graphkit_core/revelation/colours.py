"""Token classes and their colours (D66), behind a small seam: ``Highlighter`` gives a text's
tokens as (start, end, kind) with a short class name; ``colour_of`` gives a kind's colour and
weight in a style. Pygments stands in until the library survey chooses one (tree-sitter, LSP
semantic tokens, TextMate grammars and others are candidates); only this module knows it."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Protocol

from graphkit_core.syntax_lib import AVAILABLE, STANDARD_TYPES, get_lexer_by_name, get_style_by_name
from graphkit_core.syntax_lib import Token as _Token

STYLE = "monokai"  # a dark style: the view's background is dark


@dataclass(frozen=True)
class Token:
    start: int  # character offsets in the text, [start, end)
    end: int
    kind: str  # a short class name: "k" keyword, "nf" function name, "s2" string...


class Highlighter(Protocol):
    def tokens(self, text: str) -> list[Token]: ...


class _Pygments:
    def __init__(self, language: str) -> None:
        self.lexer = get_lexer_by_name(language, stripnl=False, ensurenl=False)

    def tokens(self, text: str) -> list[Token]:
        out = []
        for start, ttype, value in self.lexer.get_tokens_unprocessed(text):
            if value:
                out.append(Token(start, start + len(value), _short(ttype)))
        return out


def _short(ttype) -> str:
    while ttype not in STANDARD_TYPES:
        ttype = ttype.parent
    return STANDARD_TYPES[ttype]


class _Plain:
    """No colouring library: every text is one plain run."""

    def tokens(self, text: str) -> list[Token]:
        return []


@cache
def highlighter(language: str = "python") -> Highlighter:
    """The token source for ``language`` (plain without Pygments)."""
    return _Pygments(language) if AVAILABLE else _Plain()


@cache
def _kinds() -> dict[str, object]:
    return {short: ttype for ttype, short in STANDARD_TYPES.items()}


@cache
def colour_of(kind: str, style: str = STYLE) -> tuple[str | None, bool]:
    """A token kind's colour ('#rrggbb', None: the text's own) and whether it is bold."""
    s = get_style_by_name(style)
    found = s.style_for_token(_kinds().get(kind, _Token))
    return (f"#{found['color']}" if found["color"] else None), bool(found["bold"])


@cache
def text_colour(style: str = STYLE) -> str:
    """The style's plain text colour."""
    found = get_style_by_name(style).style_for_token(_Token.Text)
    return f"#{found['color']}" if found["color"] else "#f8f8f2"


@cache
def background(style: str = STYLE) -> str:
    """The style's background colour."""
    return get_style_by_name(style).background_color or "#272822"
