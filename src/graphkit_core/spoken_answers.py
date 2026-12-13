"""Answering the callout on the screen by saying it (qt-graphkit D54, no Qt).

The person says one of these as a whole stretch, between two pauses, and nothing else in it:

- at an offer to show something: "yes", "yes please", "start" or "okay"; "no", "not now" or "no
  thanks";
- at a question with choices: exactly the words of one of them, so "next" where Next is offered;
- "more", while the rest of the callout can be read aloud.

Only the line of the microphone (``talk.Capture``) asks this: no tool does, and typed words do not
count. It answers a callout, as its button does, and presses nothing in the window.

**Never a verdict**, whatever its button is called: not while a verdict or a press in a review is
waited for, no choice that is called like a verdict, and at a review's last step only Next. Those
are for the person's hand.
"""

from __future__ import annotations

from graphkit_core.guide import NEXT, NOT_NOW, OFFERED, START, Guide
from graphkit_core.review.kinds import KINDS, VERDICT
from graphkit_core.talk import MORE
from graphkit_core.talk.triggers import ANSWER, bare

YES = frozenset({"yes", "yes please", "start", "okay", "ok"})
NO = frozenset({"no", "not now", "no thanks"})
VERDICTS = frozenset(
    bare(words)
    for kind in KINDS.values()
    for v in kind.verdicts.values()
    for words in (v.name, v.says, v.past, v.alone)
    if words
)
HINT = "Or say “yes” or “no”."


class SpokenAnswers:
    def __init__(self, guide: Guide) -> None:
        self._guide = guide

    @property
    def on(self) -> bool:
        return self._guide.talk.triggers[ANSWER].on

    @property
    def asked(self) -> int:
        """Which callout is on the screen: a number that only grows."""
        return self._guide.said

    @property
    def hint(self) -> str:
        """For the callout of an offer, while it can be answered so."""
        guide = self._guide
        offered = guide.asking and guide.state == OFFERED
        return HINT if offered and self.on and guide.talk.listens else ""

    def meant(self, stretch: str) -> str:
        """The choice that ``stretch`` is, ``more``, or nothing (empty)."""
        guide, said = self._guide, bare(stretch)
        if not said:
            return ""
        if guide.asking and guide.state == OFFERED:
            if said in YES:
                return START
            if said in NO:
                return NOT_NOW
        elif guide.asking and not guide.for_the_hand:
            found = [c for c in guide.choices if bare(c) == said]
            if len(found) == 1 and self._may_be_said(found[0]):
                return found[0]
        taken = any(bare(c) == MORE for c in guide.choices)
        return MORE if said == MORE and not taken and guide.talk.more_now() == MORE else ""

    def _may_be_said(self, choice: str) -> bool:
        if bare(choice) in VERDICTS:
            return False
        return choice == NEXT or (self._guide.review() or {}).get("step") != VERDICT

    def take(self, stretch: str, asked: int) -> tuple[str, str]:
        """Answer with ``stretch``, which began when ``asked`` was the callout: what it answered
        (for the log) and what to tell the person for a while; empty if it is no answer."""
        choice = self.meant(stretch) if self.on and asked == self.asked else ""
        if not choice:
            return "", ""
        if choice == MORE and MORE not in self._guide.choices:
            self._guide.talk.more()
            return "more", "More"
        self._guide.choose(choice)
        said = " ".join(stretch.split()).strip(" .,!?…")
        return "question", choice if bare(said) == bare(choice) else f"{said}: {choice}"
