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

from dataclasses import dataclass, field

INTRO = ""  # before the first step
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


@dataclass
class Walk:
    """Where one review is."""

    order: str = CHANGE_FIRST
    at: str = INTRO
    seen: list[str] = field(default_factory=list)  # in the order they were first seen

    def __post_init__(self) -> None:
        if self.order not in ORDERS:  # what was remembered may be from another version
            self.order = CHANGE_FIRST

    @property
    def steps(self) -> tuple[str, ...]:
        return ORDERS[self.order]

    def go(self, step: str) -> None:
        if step != INTRO and step not in self.steps:
            raise ValueError(f"a step is one of {', '.join(self.steps)}, not {step!r}")
        self.at = step
        if step and step not in self.seen:
            self.seen.append(step)

    def set_order(self, order: str) -> None:
        """The other order, on the same step."""
        if order not in ORDERS:
            raise ValueError(f"an order is one of {', '.join(ORDERS)}, not {order!r}")
        self.order = order

    @property
    def number(self) -> int:
        """Which step this is, from 1; 0 for the introduction."""
        return self.steps.index(self.at) + 1 if self.at else 0

    @property
    def next(self) -> str | None:
        return self.steps[self.number] if self.number < len(self.steps) else None

    @property
    def previous(self) -> str | None:
        """The step before; the introduction before the first one."""
        return None if not self.at else self.steps[self.number - 2] if self.number > 1 else INTRO

    @property
    def not_seen(self) -> list[str]:
        """The steps before the verdict that were never on the screen."""
        return [s for s in self.steps if s != VERDICT and s not in self.seen]

    def describe(self) -> dict[str, str | None]:
        """For an agent: the order, the step, and what Next leads to (None: this is the last)."""
        return {"order": self.order, "step": self.at or "Introduction", "next": self.next}
