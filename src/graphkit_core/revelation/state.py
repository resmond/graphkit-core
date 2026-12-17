"""What a Revelation-renderer shows (D66): the function's lines with their colours, in the order
of the view's tense, which lines are emphasised or hidden, and the trail of a move. A renderer
paints this and decides nothing; the same state serves the app, a walkthrough and an agent's
``reveal``.

The **trail** (for now) is a bracket in the margin from a dot (the origin) to an arrow (the
destination). In a **proposal** the code is where it is: the dot is at the span, the arrow at
the gap it would go into. In **history** the code has moved: the dot is at the gap where it was,
the arrow at the span where it is now.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from graphkit_core.model import Graph
from graphkit_core.perspective.compose_rules import PRESENTED
from graphkit_core.revelation.address import AddressError
from graphkit_core.revelation.colours import colour_of
from graphkit_core.revelation.display import Display, formatter
from graphkit_core.revelation.moves import TENSES, CodeChange
from graphkit_core.revelation.spans import SpanError, SpanTree

__all__ = ["TENSES"]


@dataclass(frozen=True)
class Run:
    start: int  # characters in the line, [start, end)
    end: int
    colour: str | None  # None: the text's own colour
    bold: bool = False


@dataclass(frozen=True)
class CodeLine:
    key: int  # the line's number in the code as it is (stays with the line when it moves)
    text: str  # as drawn (a display formatter may have spaced it)
    runs: tuple[Run, ...] = ()  # in drawn columns
    source: str = ""  # the line as the code has it, when the drawn text differs


@dataclass(frozen=True)
class TrailEnd:
    key: int  # a line, by its key
    at: str  # "line": at the line's middle; "above": at the gap above it


@dataclass(frozen=True)
class Trail:
    origin: TrailEnd  # the dot
    destination: TrailEnd  # the arrow
    span: str  # what moves
    lines: tuple[int, ...]  # the moving lines' keys


@dataclass(frozen=True)
class Reveal:
    tense: str
    lines: Mapping[int, CodeLine]
    order: tuple[int, ...]  # keys, top to bottom
    numbers: Mapping[int, int]  # key -> the line number shown in the gutter
    emphasis: Mapping[int, tuple[int, int] | None] = field(default_factory=dict)  # None: all
    hidden: frozenset[int] = frozenset()
    trail: Trail | None = None
    unknown: tuple[str, ...] = ()  # addresses asked for that name no span here

    def row(self, key: int) -> int:
        return self.order.index(key)


def _code_line(tree: SpanTree, n: int) -> CodeLine:
    base = tree.line_start(n)
    runs = []
    for t in tree.tokens(n):
        colour, bold = colour_of(t.kind)
        runs.append(Run(t.start - base, t.end - base, colour, bold))
    return CodeLine(n, tree.text(n), tuple(runs))


def _lines_of(tree: SpanTree, addresses: Iterable[str], unknown: list[str]) -> dict:
    out: dict[int, tuple[int, int] | None] = {}
    for a in addresses:
        try:
            for n, chars in tree.resolve(a):
                out[n] = None if n in out and out[n] is None else chars
        except (SpanError, AddressError):
            unknown.append(a)
    return out


def reveal(
    tree: SpanTree,
    change: CodeChange | None = None,
    tense: str = "proposal",
    emphasise: Iterable[str] = (),
    hide: Iterable[str] = (),
    trail: bool = True,
    align: bool = True,
) -> Reveal:
    """The state of a renderer showing ``tree``'s function: in ``tense`` when there is a
    ``change`` (without one, the code as it is), the spans at ``emphasise`` emphasised and
    those at ``hide`` hidden (addresses: ``span:<id>``, ``span:<file>#L5-L11``...), with the
    trail of the change's first move unless ``trail`` is False. ``align`` (a preference):
    the signature's parameters drawn aligned (``display.AlignParameters``); colours and
    emphasised characters move with the characters, the code itself is unchanged."""
    if tense not in TENSES:
        raise ValueError(f"a tense is one of {', '.join(TENSES)}, not {tense!r}")
    keys = range(tree.first_line, tree.last_line + 1)
    lines = {n: _code_line(tree, n) for n in keys}
    shown: dict[int, Display] = {}
    if align:
        first, last = tree.lines("entry")
        shown = formatter("align-parameters").display(
            {n: lines[n].text for n in range(first, last + 1)}, range(first, last + 1)
        )
        for n, d in shown.items():
            runs = tuple(Run(*d.span(r.start, r.end), r.colour, r.bold) for r in lines[n].runs)
            lines[n] = CodeLine(n, d.text, runs, lines[n].text)
    if change is None:
        order, numbers = list(keys), {n: n for n in keys}
    else:
        order, numbers = change.order(tense, keys), change.numbers(tense)
    unknown: list[str] = []
    emphasis = _lines_of(tree, emphasise, unknown)
    for n, chars in emphasis.items():
        if chars is not None and n in shown:  # characters as drawn
            a, b = shown[n].span(chars[0] - 1, chars[1])
            emphasis[n] = (a + 1, b)
    hidden = frozenset(_lines_of(tree, hide, unknown))
    path = None
    if trail and change is not None and change.moves:
        m = change.moves[0]
        moving = tuple(range(m.lines[0], m.lines[1] + 1))
        if tense == "proposal":
            origin, destination = TrailEnd(moving[0], "line"), TrailEnd(m.before, "above")
        else:
            follower = next((k for k in order if k > m.lines[1] and k not in moving), None)
            gap = follower if follower is not None else order[-1]
            origin, destination = TrailEnd(gap, "above"), TrailEnd(moving[0], "line")
        path = Trail(origin, destination, m.span, moving)
    return Reveal(
        tense,
        lines,
        tuple(order),
        {k: numbers.get(k, k) for k in order},
        emphasis,
        hidden,
        path,
        tuple(unknown),
    )


# ---- the graph and the code: one fact -----------------------------------------------------
def addresses_for(graph: Graph, node_ids: Iterable[str]) -> list[str]:
    """The span addresses of shown nodes: a block by its id; a node a composite rule made by
    the blocks it holds (its members)."""
    out: list[str] = []
    for i in node_ids:
        node = graph.nodes.get(i)
        presented = node.properties.get(PRESENTED) if node is not None else None
        members = presented.get("members") if isinstance(presented, Mapping) else None
        for m in members or [i]:
            if f"span:{m}" not in out:
                out.append(f"span:{m}")
    return out


def shown_for(graph: Graph, block: str) -> str | None:
    """The shown node that stands for a block: the block itself, or the node a composite rule
    made that holds it (None: neither is shown)."""
    if block in graph.nodes:
        return block
    for node in graph.nodes.values():
        presented = node.properties.get(PRESENTED)
        if isinstance(presented, Mapping) and block in (presented.get("members") or ()):
            return node.id
    return None
