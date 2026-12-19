"""Pygments, if it is there (FreeCAD's own Python may not have it).

Every module that colours code imports the library's names from here. Without Pygments the same
names stand in: no lexer is found, every token is plain text and every style is plain, so code is
shown uncoloured instead of the host failing to start. ``AVAILABLE`` says which it is.
"""

from __future__ import annotations

try:
    from pygments.lexers import get_lexer_by_name
    from pygments.styles import get_style_by_name
    from pygments.token import STANDARD_TYPES, Token
    from pygments.util import ClassNotFound

    AVAILABLE = True
except ImportError:  # pragma: no cover - exercised by a test in a fresh interpreter
    AVAILABLE = False

    class _TokenType(tuple):
        """Token types as Pygments has them: Token.Comment.Preproc, and ``in`` for subtypes."""

        parent: _TokenType | None = None

        def __getattr__(self, name: str) -> _TokenType:
            if name.startswith("_"):
                raise AttributeError(name)
            child = _TokenType((*self, name))
            child.parent = self
            setattr(self, name, child)
            return child

        def __contains__(self, item: object) -> bool:
            return isinstance(item, tuple) and item[: len(self)] == self

    Token = _TokenType()
    STANDARD_TYPES = {Token: ""}

    class ClassNotFound(ValueError):  # noqa: N818 - the library's own name
        pass

    def get_lexer_by_name(_alias: str, **_options: object):
        raise ClassNotFound("pygments is not installed: code is shown without colours")

    class _PlainStyle:
        background_color = None

        @staticmethod
        def style_for_token(_kind: object) -> dict[str, object]:
            return {"color": None, "bold": False, "italic": False}

    def get_style_by_name(_name: str) -> type[_PlainStyle]:
        return _PlainStyle


__all__ = [
    "AVAILABLE",
    "STANDARD_TYPES",
    "ClassNotFound",
    "Token",
    "get_lexer_by_name",
    "get_style_by_name",
]
