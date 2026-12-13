"""The steps of a review and the two orders they can be taken in (D45, a provisional strategy).

- **Change first** (backward chaining: from the result to what supports it): Change, Reason,
  Evidence, Doubt, Verdict.
- **Reasons first** (forward chaining: from what is known to the result): Reason, Evidence, Change,
  Doubt, Verdict.

Doubt is always the last thing before the verdict. The person picks the order, and may pick the
other one midway: they stay on the step they are on. No step is ever closed to them: Final goes to
the verdict, which says what has not been seen.
"""

from __future__ import annotations

from collections.abc import Iterable

from graphkit_core.sequence.track import START, Cursor

INTRO = START  # before the first step
CHANGE, REASON, EVIDENCE, DOUBT, VERDICT = "Change", "Reason", "Evidence", "Doubt", "Verdict"
CHANGE_FIRST, REASONS_FIRST = "change first", "reasons first"
ORDERS = {
    CHANGE_FIRST: (CHANGE, REASON, EVIDENCE, DOUBT, VERDICT),
    REASONS_FIRST: (REASON, EVIDENCE, CHANGE, DOUBT, VERDICT),
}
ABOUT = {  # what each order is for, in the introduction
    CHANGE_FIRST: "See what is proposed, then ask why.",
    REASONS_FIRST: "Hear why something should change, then see how.",
}


class Walk(Cursor):
    """Where one review is: a cursor whose steps can change their order."""

    def __init__(
        self, order: str = CHANGE_FIRST, at: str = INTRO, seen: Iterable[str] = ()
    ) -> None:
        super().__init__((), at, seen)
        # what was remembered may be from another version
        self.order = order if order in ORDERS else CHANGE_FIRST

    @property
    def steps(self) -> tuple[str, ...]:
        return ORDERS[self.order]

    def set_order(self, order: str) -> bool:
        """The other order, on the same step; whether it is another one."""
        if order not in ORDERS:
            raise ValueError(f"an order is one of {', '.join(ORDERS)}, not {order!r}")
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
