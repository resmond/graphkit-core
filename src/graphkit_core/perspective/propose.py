"""Views that propose code (D65): when a rule set shows a function's blocks in another order than
the code has them (rows marked moved), write the change to the code that would match the view.

The change is a unified diff and a sentence saying what moved. Nothing is applied: it is a
proposal for a person to read, test, and take or leave. No Qt, and no files are read here: the
host hands in the source's text.
"""

from __future__ import annotations

import difflib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graphkit_core.perspective.compose_rules import PRESENTED, Outcome
from graphkit_core.perspective.format import RuleSet


class ProposalError(ValueError):
    """The code does not hold what the view's rows stand for."""


@dataclass(frozen=True)
class Proposal:
    file: str  # as the rule set names it
    diff: str  # unified; empty when the view and the code agree
    said: str  # what moved, in words

    def to_dict(self) -> dict[str, str]:
        return {"file": self.file, "diff": self.diff, "said": self.said}


def _block(lines: list[str], start: int) -> int:
    """The end (exclusive) of the statement at ``start``, with everything indented under it."""
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = start + 1
    while end < len(lines) and (
        not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent
    ):
        end += 1
    return end


def _find(lines: list[str], text: str, after: int) -> int:
    for i in range(after, len(lines)):
        if lines[i].strip() == text.strip():
            return i
    raise ProposalError(f"not found in the code: {text.strip()!r}")


@dataclass(frozen=True)
class Moved:
    """One move of a code-order change (D66: the data a renderer reveals it from): the span
    that moves (its stable identity, the graph's block id), its lines and the line it goes in
    front of, numbered as the code has them now (1-based)."""

    span: str
    lines: tuple[int, int]  # first and last
    before: int  # the line it goes in front of


@dataclass(frozen=True)
class Reordered:
    """A code-order change: ``proposal`` is the record (the unified diff and what moved, in
    words), kept apart from how it is revealed; ``order`` the code's lines after the change, as
    their numbers now; ``moves`` each move."""

    proposal: Proposal
    order: tuple[int, ...]
    moves: tuple[Moved, ...]


def reorder(
    source: str, function: str, rows: Sequence[Mapping[str, Any]], file: str = "code"
) -> Reordered:
    """Move each row marked ``moved: up`` (its statement, ``last_line``, with what is indented
    under it) before the row that now follows it (``first_line``), inside the function whose
    first line starts with ``function``."""
    old = source.splitlines(keepends=True)
    keys = list(range(1, len(old) + 1))  # each line by its number now
    try:
        start = next(i for i, x in enumerate(old) if x.startswith(function))
    except StopIteration:
        raise ProposalError(f"no function starting {function!r} in {file}") from None
    said, moves = [], []
    for k, row in enumerate(rows):
        if row.get("moved") != "up" or k + 1 >= len(rows):
            continue
        text = [old[n - 1] for n in keys]
        a = _find(text, str(row["last_line"]), start)
        b = _block(text, a)
        moving = keys[a:b]
        del keys[a:b]
        follower = str(rows[k + 1]["first_line"])
        t = _find([old[n - 1] for n in keys], follower, start)
        span = str((row.get("nodes") or [row.get("text", "")])[0])
        moves.append(Moved(span, (moving[0], moving[-1]), keys[t]))
        keys[t:t] = moving
        said.append(f"'{row['text']}' ({b - a} lines) moved before `{follower.strip()}`")
    new = [old[n - 1] for n in keys]
    name = Path(file).name
    diff = "".join(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}", n=3))
    return Reordered(Proposal(file, diff, "; ".join(said)), tuple(keys), tuple(moves))


def code_order(
    source: str, function: str, rows: Sequence[Mapping[str, Any]], file: str = "code"
) -> Proposal:
    """The record of ``reorder``: the unified diff and what moved, in words."""
    return reorder(source, function, rows, file).proposal


def _moved_rows(rule_set: RuleSet | None, outcome: Outcome) -> list | None:
    spec = rule_set.propose if rule_set is not None else None
    if not spec or spec.get("kind") != "code-order":
        return None
    for applied in outcome.applied:
        if applied.node not in outcome.graph:  # another pass took it in
            continue
        presented = outcome.graph.node(applied.node).properties.get(PRESENTED) or {}
        rows = presented.get("rows") or []
        if any(r.get("moved") for r in rows):
            return rows
    return None


def reordered_for(
    rule_set: RuleSet | None, outcome: Outcome, read: Callable[[str], str]
) -> Reordered | None:
    """The code-order change a chosen rule set proposes for what ``outcome`` shows, as moves
    and the record (None: it proposes none, or nothing it made has moved rows)."""
    rows = _moved_rows(rule_set, outcome)
    if rows is None:
        return None
    spec = rule_set.propose
    return reorder(read(spec["file"]), spec["function"], rows, spec["file"])


def proposal_for(
    rule_set: RuleSet | None, outcome: Outcome, read: Callable[[str], str]
) -> Proposal | None:
    """The code change a chosen rule set proposes for what ``outcome`` shows (None: it proposes
    none, or nothing it made has moved rows). ``read(file)``: the file's text, as the host
    finds it."""
    found = reordered_for(rule_set, outcome, read)
    return found.proposal if found is not None else None
