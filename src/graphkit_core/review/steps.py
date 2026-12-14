"""Where one review is in its steps (D45, D50, a provisional strategy). The steps, their two orders
and what they ask are the kind's (``kinds``): a proposed change, or a finding.

The person picks the order, and may pick the other one midway: they stay on the step they are on. No
step is ever closed to them: Final goes to the verdict, which says what has not been seen.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from graphkit_core.review.kinds import (
    CHANGE,
    CHANGE_FIRST,
    DOUBT,
    EVIDENCE,
    PROPOSED,
    REASON,
    REASONS_FIRST,
    VERDICT,
    Kind,
)
from graphkit_core.sequence.track import START, Cursor

INTRO = START  # before the first step
ORDERS, ABOUT = PROPOSED.orders, PROPOSED.about  # a proposed change's

__all__ = [
    "ABOUT",
    "CHANGE",
    "CHANGE_FIRST",
    "DOUBT",
    "EVIDENCE",
    "INTRO",
    "ORDERS",
    "REASON",
    "REASONS_FIRST",
    "VERDICT",
    "Walk",
]


class Walk(Cursor):
    """Where one review is: a cursor whose steps can change their order."""

    def __init__(
        self, order: str = "", at: str = INTRO, seen: Iterable[str] = (), kind: Kind = PROPOSED
    ) -> None:
        super().__init__((), at, seen)
        self.kind = kind
        # what was remembered may be from another version; "": the usual one
        self.order = order if order in kind.orders else kind.usual

    @property
    def steps(self) -> tuple[str, ...]:
        return self.kind.orders[self.order]

    def set_order(self, order: str) -> bool:
        """The other order, on the same step; whether it is another one."""
        orders = self.kind.orders
        if order not in orders:
            raise ValueError(f"an order is one of {', '.join(orders)}, not {order!r}")
        if order == self.order:
            return False
        self.order = order
        self.tell("order")
        return True

    @property
    def not_seen(self) -> list[str]:
        """The steps before the verdict that were never on the screen."""
        return [s for s in self.steps if s != VERDICT and s not in self.seen]

    def describe(self) -> dict[str, str | None]:
        """For an agent: the order, the step, and what Next leads to (None: this is the last)."""
        return {"order": self.order, "step": self.at or "Introduction", "next": self.next}

    def record(self) -> Mapping[str, Any]:
        """What is saved with a verdict: the order, and which steps were seen."""
        return {"order": self.order, "seen": list(self.seen), "not_seen": self.not_seen}
