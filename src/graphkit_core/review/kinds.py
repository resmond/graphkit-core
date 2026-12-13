"""What can be judged step by step, as data (D45, D50): a proposed change ("should this be made?")
and a finding ("is this true?"). Each kind has its steps in two orders, what every step asks, and
the verdicts. The walk, the frame of the pages and the panel are the same for both.

- **The result first** (backward chaining: from what is proposed or claimed to what supports it), or
  **what supports it first** (forward chaining). Doubt is always the last thing before the verdict.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

CHANGE, REASON, EVIDENCE, DOUBT, VERDICT = "Change", "Reason", "Evidence", "Doubt", "Verdict"
CLAIM = "Claim"
CHANGE_FIRST, REASONS_FIRST = "change first", "reasons first"
CLAIM_FIRST, EVIDENCE_FIRST = "claim first", "evidence first"


@dataclass(frozen=True)
class Verdict:
    """What may be decided: what its button says, what that means, whether it needs a note."""

    name: str  # as it is stored
    says: str
    means: str
    needs_note: bool
    past: str  # "Approved by Ada"
    alone: str = ""  # where the question is not beside it (a node's menu)


@dataclass(frozen=True)
class Kind:
    name: str
    subject: str  # "You judge a ..."
    asks: str
    orders: Mapping[str, tuple[str, ...]]  # the first one is the usual one
    about: Mapping[str, str]  # what each order is for
    questions: Mapping[str, str]  # by step
    verdicts: Mapping[str, Verdict]
    effect: str  # what a verdict does, in the introduction
    recommends: str  # the same at the verdict

    @property
    def usual(self) -> str:
        return next(iter(self.orders))

    @property
    def steps(self) -> tuple[str, ...]:
        return self.orders[self.usual]


def _named(*verdicts: Verdict) -> dict[str, Verdict]:
    return {v.name: v for v in verdicts}


APPROVED, REQUESTED, COMMENTED = "approved", "changes-requested", "commented"
PROPOSED = Kind(
    "change",
    "proposed change",
    "Should this change be made?",
    {
        CHANGE_FIRST: (CHANGE, REASON, EVIDENCE, DOUBT, VERDICT),
        REASONS_FIRST: (REASON, EVIDENCE, CHANGE, DOUBT, VERDICT),
    },
    {
        CHANGE_FIRST: "See what is proposed, then ask why.",
        REASONS_FIRST: "Hear why something should change, then see how.",
    },
    {
        CHANGE: "What would change?",
        REASON: "Why should it change?",
        EVIDENCE: "What supports it?",
        DOUBT: "What speaks against it?",
        VERDICT: "What do you recommend?",
    },
    _named(
        Verdict(APPROVED, "Approve", "You recommend this change as it is.", False, "Approved"),
        Verdict(
            REQUESTED,
            "Request changes",
            "Something has to change first. Say what in the note.",
            True,
            "Changes requested",
        ),
        Verdict(
            COMMENTED,
            "Comment",
            "Neither for nor against. Say what in the note.",
            True,
            "Commented",
        ),
    ),
    "A recommendation. Nothing is merged.",
    "Your verdict is a recommendation. Nothing is merged.",
)

FINDING = Kind(
    "finding",
    "finding",
    "Is this true?",
    {
        CLAIM_FIRST: (CLAIM, EVIDENCE, DOUBT, VERDICT),
        EVIDENCE_FIRST: (EVIDENCE, CLAIM, DOUBT, VERDICT),
    },
    {
        CLAIM_FIRST: "Read what is claimed, then look at the code.",
        EVIDENCE_FIRST: "Look at the code, then read what is claimed about it.",
    },
    {
        CLAIM: "What is claimed?",
        EVIDENCE: "What in the code supports it?",
        DOUBT: "What speaks against it?",
        VERDICT: "Is this true?",
    },
    _named(
        Verdict(
            "accepted",
            "Right",
            "The claim is right. Saves your verdict on it: accepted",
            False,
            "Right",
            "The claim is right",
        ),
        Verdict(
            "rejected",
            "Wrong",
            "The claim is wrong. Saves your verdict on it: rejected",
            False,
            "Wrong",
            "The claim is wrong",
        ),
        Verdict(
            "corrected",
            "Partly right...",
            "Say which fields should have been different. Saves your verdict on it: corrected",
            False,
            "Partly right",
            "The claim is partly right...",
        ),
    ),
    "It is kept beside the answer, which is not changed.",
    "Your verdict is kept beside the answer. The answer is not changed.",
)
KINDS = {k.name: k for k in (PROPOSED, FINDING)}
