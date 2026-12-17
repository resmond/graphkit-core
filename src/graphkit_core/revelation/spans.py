"""A function's source as a tree of spans (D66): function, statement, line, token.

A span is addressed by its **stable identity**: a statement by its ast field path inside the
function (``body-7``, ``body-6-body-0-handlers-0``), as the graph's flow blocks are (codegraph's
basic blocks, keyed by the path of their first statement); a line by its statement and its
place in it (``body-7/L2``); a token by its line and its place in that (``body-7/L2/T3``). The
function's own lines (its ``def`` up to the body) are ``entry``. Spans keep character offsets
into the source; line and column ranges are worked out when asked (``lines``, ``columns``).

**Blocks** are the graph's: a run of statements in one body, from its first (or the one after a
compound statement) to the next compound statement's header, or a raise or return. A ``try`` is
no block of its own: its body, handlers and branches are. So ``body-0`` holds the docstring,
``title = title.strip()`` and ``if not title:``, as the flow fixture's ``body-0`` does.
"""

from __future__ import annotations

import ast
import bisect
from collections.abc import Iterator
from dataclasses import dataclass, field

from graphkit_core.revelation.address import Address, AddressError, parse_address
from graphkit_core.revelation.colours import Highlighter, Token, highlighter

ENTRY = "entry"  # the function's own lines: the graph's entry block
BODIES = ("body", "handlers", "orelse", "finalbody", "cases")
COMPOUND = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Match)
ENDS_RUN = (ast.Raise, ast.Return, ast.Continue, ast.Break)


class SpanError(LookupError):
    """No such function or span."""


@dataclass(frozen=True)
class Span:
    address: str
    kind: str  # function, block, statement, line, token
    start: int  # character offsets into the source, [start, end)
    end: int
    children: tuple[Span, ...] = field(default=(), repr=False)
    token: str = ""  # a token's class (colours.Token.kind)


class SpanTree:
    """The spans of one function in ``source`` (``spans_of`` makes it)."""

    def __init__(self, source: str, function: str, file: str = "", language: str = "python"):
        self.source, self.file = source, file
        self._starts = [0]
        for i, ch in enumerate(source):
            if ch == "\n":
                self._starts.append(i + 1)
        node, self.name = _find(ast.parse(source), source, function)
        self._tokens = self._lexed(highlighter(language), node.lineno, node.end_lineno)
        self.by_address: dict[str, Span] = {}
        self.blocks: dict[str, Span] = {}
        self._owner: dict[int, str] = {}  # line number -> the innermost statement's address
        first_body = node.body[0].lineno
        head = (node.lineno, first_body - 1 if first_body > node.lineno else node.lineno)
        statements = [self._header(node, head)]
        statements += self._statements(node, [])
        self._block(ENTRY, self._at(node.lineno, 0), self._line_end(head[1]))
        self._blocks(node, [])
        self.function = self._add(
            Span(
                self.name,
                "function",
                statements[0].start,
                self._at(node.end_lineno, node.end_col_offset),
                tuple(statements),
            )
        )
        self.first_line, self.last_line = node.lineno, node.end_lineno

    # ---- positions -------------------------------------------------------------------------
    def _at(self, line: int, col_bytes: int) -> int:
        """The character offset of an ast position (its column counts UTF-8 bytes)."""
        start = self._starts[line - 1]
        text = self.source[start : self._line_end(line)]
        return start + len(text.encode("utf-8")[:col_bytes].decode("utf-8", "replace"))

    def _line_end(self, line: int) -> int:
        end = self._starts[line] - 1 if line < len(self._starts) else len(self.source)
        return end

    def line_of(self, offset: int) -> int:
        """The 1-based line of a character offset."""
        return bisect.bisect_right(self._starts, offset)

    def lines(self, address: str) -> tuple[int, int]:
        """The first and last line (1-based) of the span ``address``, worked out now."""
        span = self.span(address)
        return self.line_of(span.start), self.line_of(max(span.start, span.end - 1))

    def columns(self, address: str) -> tuple[int, int]:
        """The first and last character (1-based, on their own lines) of ``address``."""
        span = self.span(address)
        a = span.start - self._starts[self.line_of(span.start) - 1] + 1
        last = max(span.start, span.end - 1)
        return a, last - self._starts[self.line_of(last) - 1] + 1

    def line_start(self, line: int) -> int:
        """The character offset where a line starts."""
        return self._starts[line - 1]

    def text(self, line: int) -> str:
        return self.source[self._starts[line - 1] : self._line_end(line)]

    # ---- looking spans up -------------------------------------------------------------------
    def span(self, address: str) -> Span:
        found = self.blocks.get(address) or self.by_address.get(address)
        if found is None:
            raise SpanError(f"no span {address!r} in {self.name}")
        return found

    def owner(self, line: int) -> str | None:
        """The innermost statement (or ``entry``) a line belongs to."""
        return self._owner.get(line)

    def block_at(self, line: int) -> str | None:
        """The block a line belongs to: the smallest block holding it."""
        start, end = self._starts[line - 1], self._line_end(line)
        holding = [b for b in self.blocks.values() if b.start <= end and start < b.end]
        if not holding:
            return None
        return min(holding, key=lambda b: b.end - b.start).address

    def resolve(self, address: str | Address) -> list[tuple[int, tuple[int, int] | None]]:
        """The lines an address covers, each with its characters (1-based, inclusive; None:
        the whole line). ``span:<id>`` covers its span's lines; ``#L..`` the lines named."""
        a = parse_address(address) if isinstance(address, str) else address
        if a.file is not None and self.file and not _same_file(a.file, self.file):
            raise AddressError(f"{a} is not in {self.file}")
        if a.id is not None:
            first, last = self.lines(a.id)
            return [(n, None) for n in range(first, last + 1)]
        first, last = a.lines or (0, 0)
        if first < 1 or last > len(self._starts):
            raise AddressError(f"{a}: the file has {len(self._starts)} lines")
        return [(n, a.chars) for n in range(first, last + 1)]

    def walk(self) -> Iterator[Span]:
        stack = [self.function]
        while stack:
            span = stack.pop()
            yield span
            stack.extend(reversed(span.children))

    # ---- building ---------------------------------------------------------------------------
    def _add(self, span: Span) -> Span:
        self.by_address[span.address] = span
        return span

    def _header(self, node: ast.AST, head: tuple[int, int]) -> Span:
        lines = tuple(self._line(ENTRY, n, n - head[0] + 1) for n in range(head[0], head[1] + 1))
        start = self._at(node.lineno, 0)
        return self._add(Span(ENTRY, "statement", start, self._line_end(head[1]), lines))

    def _statements(self, node: ast.AST, path: list[str]) -> list[Span]:
        out = []
        for name in BODIES:
            for i, child in enumerate(getattr(node, name, None) or ()):
                if not hasattr(child, "lineno"):
                    continue  # a match case has no position of its own
                p = [*path, name, str(i)]
                inner = self._statements(child, p)
                address = "-".join(p)
                first, last = child.lineno, child.end_lineno
                held = {n for s in inner for n in range(*self._span_lines(s))}
                lines = []
                for n in range(first, last + 1):
                    if n not in held:
                        lines.append(self._line(address, n, n - first + 1))
                start = self._at(child.lineno, child.col_offset)
                end = self._at(child.end_lineno, child.end_col_offset)
                kids = tuple(sorted([*inner, *lines], key=lambda s: s.start))
                out.append(self._add(Span(address, "statement", start, end, kids)))
        return out

    def _span_lines(self, span: Span) -> tuple[int, int]:
        return self.line_of(span.start), self.line_of(max(span.start, span.end - 1)) + 1

    def _line(self, owner: str, n: int, k: int) -> Span:
        self._owner[n] = owner
        start, end = self._starts[n - 1], self._line_end(n)
        address = f"{owner}/L{k}"
        tokens = tuple(
            self._add(Span(f"{address}/T{j}", "token", t.start, t.end, (), t.kind))
            for j, t in enumerate(self.tokens(n), 1)
        )
        return self._add(Span(address, "line", start, end, tokens))

    def _lexed(self, lex: Highlighter, first: int, last: int) -> dict[int, list[Token]]:
        """The tokens of lines ``first`` to ``last``, lexed together (a string over several
        lines stays one), cut at line ends; offsets into the source."""
        base = self._starts[first - 1]
        out: dict[int, list[Token]] = {n: [] for n in range(first, last + 1)}
        for t in lex.tokens(self.source[base : self._line_end(last)]):
            a, b = base + t.start, base + t.end
            while a < b:
                n = self.line_of(a)
                cut = min(b, self._line_end(n))
                if cut > a and n in out:
                    out[n].append(Token(a, cut, t.kind))
                a = max(cut, a) + (1 if cut < b else 0)
        return out

    def tokens(self, line: int) -> list[Token]:
        """A line's tokens (offsets into the source)."""
        return list(self._tokens.get(line, ()))

    def _block(self, address: str, start: int, end: int) -> None:
        self.blocks[address] = Span(address, "block", start, end)

    def _header_end(self, node: ast.AST) -> int:
        """Where a compound statement's header ends: the end of the line before its body."""
        body = getattr(node, "body", None) or getattr(node, "cases", None)
        if not body:
            return self._at(node.end_lineno, node.end_col_offset)
        first = body[0].lineno
        if first > node.lineno:
            return self._line_end(first - 1)
        return self._at(first, body[0].col_offset)

    def _blocks(self, node: ast.AST, path: list[str]) -> None:
        for name in BODIES:
            run: list[tuple[str, ast.AST]] = []
            for i, child in enumerate(getattr(node, name, None) or ()):
                p = [*path, name, str(i)]
                if isinstance(child, ast.ExceptHandler):
                    self._block(
                        "-".join(p),
                        self._at(child.lineno, child.col_offset),
                        self._header_end(child),
                    )
                    self._blocks(child, p)
                    continue
                if not hasattr(child, "lineno"):
                    self._blocks(child, p)  # a match case: its body's blocks
                    continue
                if isinstance(child, (ast.Try, ast.TryStar)):
                    self._close(run)
                    run = []
                    self._blocks(child, p)
                    continue
                run.append(("-".join(p), child))
                if isinstance(child, COMPOUND):
                    self._close(run)
                    run = []
                    self._blocks(child, p)
                elif isinstance(child, ENDS_RUN):
                    self._close(run)
                    run = []
            self._close(run)

    def _close(self, run: list[tuple[str, ast.AST]]) -> None:
        if not run:
            return
        address, first = run[0]
        last = run[-1][1]
        if isinstance(last, COMPOUND):
            end = self._header_end(last)
        else:
            end = self._at(last.end_lineno, last.end_col_offset)
        self._block(address, self._at(first.lineno, first.col_offset), end)


def _same_file(a: str, b: str) -> bool:
    return a == b or a.endswith("/" + b.rsplit("/", 1)[-1]) or b.endswith("/" + a)


def _find(tree: ast.Module, source: str, function: str) -> tuple[ast.AST, str]:
    """The function named by its qualified name (``Materials.add``) or by the start of its
    ``def`` line (``"    def add("``, as a rule set's ``propose.function`` gives it)."""
    lines = source.splitlines()
    by_line = "def " in function

    def visit(node: ast.AST, prefix: str):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                name = f"{prefix}{child.name}"
                if not isinstance(child, ast.ClassDef):
                    if by_line and lines[child.lineno - 1].startswith(function):
                        return child, name
                    if not by_line and name == function:
                        return child, name
                found = visit(child, name + ".")
                if found:
                    return found
        return None

    found = visit(tree, "")
    if found is None:
        raise SpanError(f"no function {function!r}")
    return found


def spans_of(source: str, function: str, file: str = "", language: str = "python") -> SpanTree:
    """The spans of ``function`` (a qualified name or the start of its ``def`` line)."""
    return SpanTree(source, function, file, language)
