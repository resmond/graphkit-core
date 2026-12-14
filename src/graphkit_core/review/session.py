"""One proposed change being judged (D45): the subject, git's diff of it, where the person is in the
steps, and what of it is marked in the diff now. A host draws it and passes on what is pressed.

The marks follow the steps, so that at first the change is seen with nobody's opinion in it: the
evidence is marked at Evidence, the doubt at Doubt, both at the verdict.
"""

from __future__ import annotations

from collections.abc import Mapping
from subprocess import SubprocessError
from typing import Any

from graphkit_core.exhibit.change import (
    Change,
    ChangeExhibit,
    ChangePlace,
    change_exhibit,
    read_change,
)
from graphkit_core.exhibit.change_desk import places_of
from graphkit_core.exhibit.model import DOUBT as DOUBT_ROLE
from graphkit_core.exhibit.model import EVIDENCE as EVIDENCE_ROLE
from graphkit_core.exhibit.model import ExhibitError
from graphkit_core.exhibit.sources import Checkouts
from graphkit_core.review.steps import CHANGE_FIRST, DOUBT, EVIDENCE, VERDICT, Walk
from graphkit_core.review.subject import ProposedChange


class ReviewSession:
    def __init__(
        self, subject: ProposedChange, checkouts: Checkouts, order: str = CHANGE_FIRST
    ) -> None:
        self.subject, self.walk = subject, Walk(order)
        self.change: Change | None = None
        self.problem = ""  # why there is no diff
        self.verdict: Mapping[str, Any] | None = None  # the last one given here
        git = checkouts.of(subject.project)
        if git is None:
            self.problem = f"no checkout is set for project {subject.project or '(none)'}"
            return
        try:
            self.change = read_change(git, subject.base, subject.head)
        except ExhibitError as exc:
            self.problem = str(exc)
        except (OSError, SubprocessError) as exc:
            self.problem = f"git did not answer: {exc}"

    def judged(self, record: Mapping[str, Any]) -> None:
        """A person's verdict was written just now."""
        self.verdict = dict(record)
        self.walk.tell("verdict")

    def _points(self) -> list[tuple[str, str, str]]:
        s, at = self.subject, self.walk.at
        out = []
        for role, word, points, steps in (
            (EVIDENCE_ROLE, "Evidence", s.evidence, (EVIDENCE, VERDICT)),
            (DOUBT_ROLE, "Doubt", s.doubt, (DOUBT, VERDICT)),
        ):
            if at in steps:
                out += [
                    (role, f"{word} {n}", str(p.place))
                    for n, p in enumerate(points, 1)
                    if p.place is not None
                ]
        return out

    def exhibit(self) -> ChangeExhibit:
        """The change with what is marked now (ExhibitError: why there is none)."""
        if self.change is None:
            raise ExhibitError(self.problem)
        s = self.subject
        ex = change_exhibit(self.change, s.name, s.title, s.project)
        return ex.marked(places_of(self._points(), ex))

    def place(self, ident: str) -> ChangePlace | None:
        """The place a page's link names: ``evidence-1``, ``doubt-2``."""
        role, _, number = ident.partition("-")
        points = {EVIDENCE_ROLE: self.subject.evidence, DOUBT_ROLE: self.subject.doubt}.get(role)
        if not points or not number.isdigit() or not 1 <= int(number) <= len(points):
            return None
        return points[int(number) - 1].place
