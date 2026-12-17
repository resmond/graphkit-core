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


def code_order(
    source: str, function: str, rows: Sequence[Mapping[str, Any]], file: str = "code"
) -> Proposal:
    """Move each row marked ``moved: up`` (its statement, ``last_line``, with what is indented
    under it) before the row that now follows it (``first_line``), inside the function whose
    first line starts with ``function``."""
    old = source.splitlines(keepends=True)
    new = list(old)
    try:
        start = next(i for i, x in enumerate(new) if x.startswith(function))
    except StopIteration:
        raise ProposalError(f"no function starting {function!r} in {file}") from None
    said = []
    for k, row in enumerate(rows):
        if row.get("moved") != "up" or k + 1 >= len(rows):
            continue
        a = _find(new, str(row["last_line"]), start)
        b = _block(new, a)
        moving = new[a:b]
        del new[a:b]
        follower = str(rows[k + 1]["first_line"])
        t = _find(new, follower, start)
        new[t:t] = moving
        said.append(f"'{row['text']}' ({b - a} lines) moved before `{follower.strip()}`")
    name = Path(file).name
    diff = "".join(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}", n=3))
    return Proposal(file, diff, "; ".join(said))


def proposal_for(
    rule_set: RuleSet | None, outcome: Outcome, read: Callable[[str], str]
) -> Proposal | None:
    """The code change a chosen rule set proposes for what ``outcome`` shows (None: it proposes
    none, or nothing it made has moved rows). ``read(file)``: the file's text, as the host
    finds it."""
    spec = rule_set.propose if rule_set is not None else None
    if not spec or spec.get("kind") != "code-order":
        return None
    for applied in outcome.applied:
        if applied.node not in outcome.graph:  # another pass took it in
            continue
        presented = outcome.graph.node(applied.node).properties.get(PRESENTED) or {}
        rows = presented.get("rows") or []
        if any(r.get("moved") for r in rows):
            return code_order(read(spec["file"]), spec["function"], rows, spec["file"])
    return None
