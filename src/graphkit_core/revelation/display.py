"""How code is drawn, as against what it is (D66): preference-based formatting for display only.

A ``Formatter`` gives some lines a display text and a column map (each source column, 0 to the
line's length, to its column in the display text), so colours and emphasised characters land
on the same characters when drawn. The source, the spans' identities and the record are never
changed: that is why character ranges are worked out at draw time. It sits behind the same kind
of seam as the token colours, so the library the survey chooses (a formatter such as ruff's, or
tree-sitter's queries) can take over.

``align_parameters`` (the owner, 2026-12-17: "vertically aligning the start of each parameter
value"): in a run of consecutive parameter lines (``name: annotation = default,``), the
annotations start in one column after ``name:`` and the ``= default`` parts in another.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

_PARAM = re.compile(r"^(?P<indent>\s*)(?P<name>\*{0,2}[A-Za-z_]\w*):\s*(?P<rest>\S.*)$")
_OPEN, _CLOSE = "([{", ")]}"


@dataclass(frozen=True)
class Display:
    text: str  # as drawn
    columns: tuple[int, ...]  # source column (0..len) -> display column

    def span(self, start: int, end: int) -> tuple[int, int]:
        """A source [start, end) as drawn."""
        last = len(self.columns) - 1
        a = self.columns[min(start, last)]
        if end <= start:
            return a, a
        return a, self.columns[min(end - 1, last)] + 1  # just after the last character


class Formatter(Protocol):
    def display(self, lines: Mapping[int, str], keys: Iterable[int]) -> dict[int, Display]: ...


def _equals(rest: str) -> int | None:
    """Where a top-level `` = `` starts in a parameter's annotation-and-default, or None."""
    depth, quote = 0, None
    for i, ch in enumerate(rest):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth -= 1
        elif ch == "=" and depth == 0 and rest[i - 1 : i] == " " and rest[i + 1 : i + 2] == " ":
            return i - 1
    return None


@dataclass(frozen=True)
class _Param:
    key: int
    indent: str
    name: str
    ann: str  # the annotation (with a trailing comma when there is no default)
    default: str  # from "=" on, or ""
    ann_at: int  # source columns: where the annotation starts
    eq_at: int | None  # where "=" starts


def _param(key: int, line: str) -> _Param | None:
    m = _PARAM.match(line)
    if m is None:
        return None
    rest, rest_at = m.group("rest"), m.start("rest")
    eq = _equals(rest)
    if eq is None:
        return _Param(key, m.group("indent"), m.group("name"), rest.rstrip(), "", rest_at, None)
    ann = rest[:eq].rstrip()
    default = rest[eq:].lstrip()
    eq_at = rest_at + eq + (len(rest[eq:]) - len(rest[eq:].lstrip()))
    return _Param(key, m.group("indent"), m.group("name"), ann, default, rest_at, eq_at)


class AlignParameters:
    """Annotations in one column, ``= default`` in another, per run of parameter lines."""

    def display(self, lines: Mapping[int, str], keys: Iterable[int]) -> dict[int, Display]:
        out: dict[int, Display] = {}
        run: list[_Param] = []
        for k in [*sorted(keys), None]:
            p = _param(k, lines[k]) if k is not None and k in lines else None
            if p is not None and (not run or (run[-1].key == k - 1 and p.indent == run[0].indent)):
                run.append(p)
                continue
            if len(run) > 1:
                out.update(self._aligned(run, lines))
            run = [p] if p is not None else []
        return out

    def _aligned(self, run: list[_Param], lines: Mapping[int, str]) -> dict[int, Display]:
        indent = len(run[0].indent)
        ann_col = indent + max(len(p.name) for p in run) + 2  # after "name: "
        with_default = [p for p in run if p.default]
        eq_col = ann_col + max((len(p.ann) for p in with_default), default=0) + 1
        out = {}
        for p in run:
            src = lines[p.key]
            head = f"{p.indent}{p.name}:"
            text = head + " " * (ann_col - len(head)) + p.ann
            cols = list(range(len(head)))  # the name and its colon stay
            cols += [ann_col] * (p.ann_at - len(head))  # the spaces before the annotation
            cols += [ann_col + i for i in range(len(p.ann))]
            if p.default:
                text += " " * (eq_col - len(text)) + p.default
                gap = p.eq_at - (p.ann_at + len(p.ann))
                cols += [eq_col] * gap
                cols += [eq_col + i for i in range(len(src) - p.eq_at)]
            else:
                cols += [len(text)] * (len(src) - p.ann_at - len(p.ann))
            cols.append(len(text))
            out[p.key] = Display(text, tuple(cols))
        return out


FORMATTERS: dict[str, Formatter] = {"align-parameters": AlignParameters()}


def formatter(name: str = "align-parameters") -> Formatter:
    return FORMATTERS[name]
