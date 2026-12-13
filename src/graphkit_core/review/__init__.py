"""Judging something step by step (decision D45; no UI toolkit; a provisional strategy).

What is judged is the **subject**: a *proposed change* ("should this be made?") or a *finding* ("is
this true?", the Lenses review: ``graphkit_core.lens``). The steps are the same, in one of two
orders the person chooses.

- ``subject``: a proposed change from its file, its points and its checks.
- ``steps``: the steps, the two orders, and moving through them.
- ``session``: one change being judged, and what is marked in its diff.
- ``verdicts``: what may be decided, and where it is written.
- ``page``: what the panel says at each step, as Markdown.
"""

from graphkit_core.review.session import ReviewSession
from graphkit_core.review.steps import (
    CHANGE,
    CHANGE_FIRST,
    DOUBT,
    EVIDENCE,
    INTRO,
    ORDERS,
    REASON,
    REASONS_FIRST,
    VERDICT,
    Walk,
)
from graphkit_core.review.subject import Point, ProposedChange, ReviewError, ReviewFolder
from graphkit_core.review.verdicts import VERDICTS, VerdictStore

__all__ = [
    "CHANGE",
    "CHANGE_FIRST",
    "DOUBT",
    "EVIDENCE",
    "INTRO",
    "ORDERS",
    "REASON",
    "REASONS_FIRST",
    "VERDICT",
    "VERDICTS",
    "Point",
    "ProposedChange",
    "ReviewError",
    "ReviewFolder",
    "ReviewSession",
    "VerdictStore",
    "Walk",
]
