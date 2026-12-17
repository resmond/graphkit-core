"""The Revelation-renderer's core (D66; the owner's long form: "Revelation-enhanced structured
information Renderer"): code as a tree of addressable spans, a change to it as moves, and the
state a renderer draws. No Qt: qt-graphkit's ``RevelationView`` paints what this decides.

- ``spans``: a function's source as spans (function, statement, line, token), each with a
  **stable identity address**: the id the graph uses for that block or statement (the ast
  field path inside the function, ``body-7``, ``body-6-body-0-handlers-0``), so a graph node
  and its code are one fact. Line and character ranges are worked out when asked.
- ``address``: ``span:<id>``, ``span:<file>#L5-L11``, ``span:<file>#L6:42-80``.
- ``colours``: token classes and their colours, through a small seam (Pygments stands in until
  the library survey chooses); ``display``: formatting for display only (parameters aligned),
  with a column map so colours and emphasis stay on their characters.
- ``moves``: a code-order change as moves (which span, from where, to where), with the unified
  diff kept apart as **the record**.
- ``state``: what a renderer shows: lines in the order of the view's **tense** (history or
  proposal), emphasis, visibility and the **trail**.
"""

from graphkit_core.revelation.address import Address, AddressError, parse_address
from graphkit_core.revelation.colours import (
    Highlighter,
    Token,
    background,
    colour_of,
    highlighter,
    text_colour,
)
from graphkit_core.revelation.display import Display, Formatter, formatter
from graphkit_core.revelation.moves import CodeChange, Move, change_for, code_change
from graphkit_core.revelation.spans import Span, SpanError, SpanTree, spans_of
from graphkit_core.revelation.state import (
    TENSES,
    CodeLine,
    Reveal,
    Run,
    Trail,
    TrailEnd,
    addresses_for,
    reveal,
    shown_for,
)

__all__ = [
    "TENSES",
    "Address",
    "AddressError",
    "CodeChange",
    "CodeLine",
    "Display",
    "Formatter",
    "Highlighter",
    "Move",
    "Reveal",
    "Run",
    "Span",
    "SpanError",
    "SpanTree",
    "Token",
    "Trail",
    "TrailEnd",
    "addresses_for",
    "background",
    "change_for",
    "code_change",
    "colour_of",
    "formatter",
    "highlighter",
    "parse_address",
    "reveal",
    "shown_for",
    "spans_of",
    "text_colour",
]
