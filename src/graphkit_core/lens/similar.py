"""Verdicts already given on similar claims (no Qt), shown before the next one is decided (D44).

**The rule of similarity** (``alike``) is made of facts in the records only, never a guess. Two
members of one collection are similar when both hold:

1. **The same kind of function**, as its name tells it: two constructors, or two destructors. Of
   any other function only the class is known, so it must be the same class.
2. **The same kind of answer**: the same fields, each with the same value. A field with a list
   counts as the same when the lists have a value in common (or are both empty). The summary, the
   evidence and the model's own confidence are not compared.

Compared is what the model answered, as that is what the verdicts were about. Similar is not the
same case: the page says so, and shows every verdict, also when they all agree with the claim.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from graphkit_core.lens.doubt import PROSE, _same
from graphkit_core.lens.results import Result, Results, Review

MOST = 5  # shown at once
CONSTRUCTOR, DESTRUCTOR, MEMBER = "constructor", "destructor", "member"
RULE = (
    "Similar means: the same kind of function (both constructors, both destructors, else the same "
    "class) and the same fields in the answer with the same values, or for a list a value in "
    "common. It does not mean the same case."
)


def _names(symbol: str) -> list[str]:
    """The parts of a C++ name, without template arguments and parameters."""
    head, operator, _ = symbol.partition("::operator")
    while (shorter := re.sub(r"<[^<>]*>|\([^()]*\)", "", head)) != head:
        head = shorter
    return [p.strip() for p in head.split("::")] + (["operator"] if operator else [])


def kind_of(rec: Result) -> tuple[str, str] | None:
    """What kind of function it is: a constructor or destructor (of any class), else a member of
    its class; None when its name does not tell."""
    parts = _names(rec.symbol)
    if len(parts) < 2 or not all(parts):
        return None
    if parts[-1].startswith("~"):
        return DESTRUCTOR, ""
    if parts[-1] == parts[-2]:
        return CONSTRUCTOR, ""
    if re.search(rf"@N@{re.escape(parts[-2])}@F", rec.uid):  # clang's name: a namespace, no class
        return None
    return MEMBER, "::".join(parts[:-1])


def _compared(answer: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in answer.items() if k not in PROSE}


def alike(a: Result, b: Result) -> bool:
    """The rule of similarity, as the module says it."""
    kind, ours, theirs = kind_of(a), _compared(a.answer), _compared(b.answer)
    if kind is None or kind != kind_of(b) or not ours or ours.keys() != theirs.keys():
        return False
    return all(_near(v, theirs[k]) for k, v in ours.items())


def _near(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list) and a and b:
        return bool(set(map(str, a)) & set(map(str, b)))
    return _same(a, b)


@dataclass(frozen=True)
class Earlier:
    """A verdict on a similar claim. ``differs``: the fields whose lists are not quite the same,
    with that member's values."""

    record: Result
    review: Review
    differs: Mapping[str, Any]


@dataclass(frozen=True)
class Similar:
    shown: tuple[Earlier, ...]  # at most ``MOST``: the same answer first, then the latest
    verdicts: Mapping[str, int]  # of all of them, also those not shown

    @property
    def total(self) -> int:
        return sum(self.verdicts.values())


def similar(results: Results, uid: str) -> Similar:
    """The verdicts given in this collection on claims similar to ``uid``'s."""
    rec = results.records[uid]
    found = []
    for other, review in results.reviews.items():
        theirs = results.records[other]
        if other != uid and alike(rec, theirs):
            ours = _compared(rec.answer)
            differs = {
                k: v for k, v in theirs.answer.items() if k in ours and not _same(ours[k], v)
            }
            found.append(Earlier(theirs, review, differs))
    found.sort(key=lambda e: e.review.at, reverse=True)
    found.sort(key=lambda e: len(e.differs))
    return Similar(tuple(found[:MOST]), Counter(e.review.verdict for e in found))
