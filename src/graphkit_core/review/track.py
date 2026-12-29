"""A review as a sequence (D49, proposed): its steps as a strip, and what there is to say at each,
for a presenter's window. The cursor is the review's own ``Walk``, so there is no second one.

The order may change midway, so "done" is a step that was on the screen, not one before the cursor.
"""

from __future__ import annotations

from collections.abc import Callable

from graphkit_core.review.page import ASKS, RECOMMENDS
from graphkit_core.review.session import ReviewSession
from graphkit_core.review.steps import CHANGE, DOUBT, EVIDENCE, INTRO, REASON, VERDICT
from graphkit_core.review.subject import Point
from graphkit_core.review.verdicts import VERDICTS
from graphkit_core.sequence.model import AHEAD, DONE, NOW, Mark, Strip
from graphkit_core.sequence.track import Notes, Piece, Track

FILES = 8  # named at most, at Change


class ReviewTrack(Track):
    def __init__(self, session: ReviewSession, moved: Callable[[], None] = lambda: None) -> None:
        """``moved()``: before a move made here, as it is a person's (a guide then pauses)."""
        super().__init__(session.walk)
        self.session, self.moved = session, moved

    def go(self, step: str) -> None:
        self.moved()
        super().go(step)

    @property
    def verdict(self) -> str:
        """The one given here, in a word or two ("": none yet)."""
        given = self.session.verdict
        return VERDICTS[given["verdict"]].past if given else ""

    def strip(self) -> Strip:
        w = self.session.walk
        marks = tuple(
            Mark(
                step,
                step,
                NOW if step == w.at else DONE if step in w.seen else AHEAD,
                is_key=step == VERDICT,
                tip=ASKS[step],
            )
            for step in w.steps
        )
        return Strip(
            self.session.subject.title,
            marks,
            w.at,
            start="Introduction",
            end=self.verdict or "Verdict given",
            reached=bool(self.verdict),
            about=w.order.capitalize(),
            can_previous=w.previous is not None,
            can_next=w.next is not None,
        )

    def notes(self) -> Notes:
        w, s = self.session.walk, self.session.subject
        after = w.next
        came = waits = ""
        if given := self.session.verdict:
            came = f"{self.verdict}: {given['note']}" if given.get("note") else self.verdict
        elif w.at == VERDICT:
            waits = "A verdict. It is given in the main window."
        return Notes(
            ASKS[w.at] if w.at else s.asks,
            tuple(self._words(w.at)),
            after or "",
            self._first(after) if after else "",
            waits,
            came,
            self.session.problem,
            do="Give your verdict in the main window" if waits else "",
        )

    # ---- what there is to say ------------------------------------------------------------------
    def _words(self, step: str) -> list[Piece]:
        s, change = self.session.subject, self.session.change
        if step == INTRO:
            return [Piece(s.summary)] if s.summary else []
        if step == REASON:
            return [Piece(s.reason or "No reason is given.")]
        if step == CHANGE:
            out = [Piece(s.summary)] if s.summary else []
            if change is not None:
                names = [f"`{f.path.rpartition('/')[2]}`" for f in change.files]
                more = [f"and {len(names) - FILES} more"] if len(names) > FILES else []
                out.append(Piece(", ".join(names[:FILES] + more), change.size))
            return out
        if step == EVIDENCE:
            checks = ", ".join(f"{c.name}: {c.result}" for c in s.checks)
            return [
                *self._points(s.evidence, "Evidence", "No evidence is given."),
                *([Piece(checks, "Checks that were run")] if checks else []),
            ]
        if step == DOUBT:
            return self._points(s.doubt, "Doubt", "No doubt is given.")
        missed = self.session.walk.not_seen
        return [
            *([Piece(", ".join(missed), "Not seen yet")] if missed else []),
            Piece(RECOMMENDS),
        ]

    def _points(self, points: tuple[Point, ...], word: str, none: str) -> list[Piece]:
        out = []
        for n, p in enumerate(points, 1):
            at = ""
            if p.place is not None:
                name = p.place.path.rpartition("/")[2]
                at = f": {name}, {p.place.words}" if p.place.side else f": {name}"
            out.append(Piece(p.text, f"{word} {n}{at}"))
        return out or [Piece(none)]

    def _first(self, step: str) -> str:
        """A step in a line: what it asks, and how much there is."""
        s = self.session.subject
        many = {EVIDENCE: len(s.evidence), DOUBT: len(s.doubt)}.get(step)
        return ASKS[step] if many is None else f"{ASKS[step]} ({many})"
