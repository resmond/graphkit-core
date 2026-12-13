"""What the review panel says at each step, as HTML for a simple page widget (D45).

The frame around it is ours; what the review file says goes through ``render``, the host's own safe
Markdown (no HTML, no pictures, no links of its own), so text in the file can neither act nor look
like a part of the panel. Links are ``ev:<kind>:<id>`` (``exhibit.page.event_of``): ``file`` and a
number, ``place`` and ``evidence-1``, ``step`` and its name.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from graphkit_core.exhibit.change import Change
from graphkit_core.exhibit.change_page import MARKS, STANDARD, look
from graphkit_core.exhibit.model import DOUBT as DOUBT_ROLE
from graphkit_core.exhibit.model import EVIDENCE as EVIDENCE_ROLE
from graphkit_core.exhibit.places import PlaceError
from graphkit_core.review.frame import StepPage, _e
from graphkit_core.review.kinds import CHANGE, DOUBT, EVIDENCE, PROPOSED, REASON, VERDICT
from graphkit_core.review.steps import Walk
from graphkit_core.review.subject import Point, ProposedChange
from graphkit_core.review.verdicts import VERDICTS

RECOMMENDS, ASKS = PROPOSED.recommends, PROPOSED.questions


class ReviewPage(StepPage):
    """A proposed change's pages."""

    def __init__(
        self,
        subject: ProposedChange,
        change: Change | None,
        walk: Walk,
        render: Callable[[str], str],
        dark: bool = False,
        problem: str = "",  # why there is no change to show
        verdicts: Sequence[Mapping[str, Any]] = (),
        colours: str = STANDARD,  # of removed and added
    ) -> None:
        super().__init__(walk, render, dark)
        self.s, self.change, self.colours = subject, change, colours
        self.problem, self.verdicts = problem, verdicts

    # ---- what it is --------------------------------------------------------------------------
    def title(self) -> str:
        return self.s.title

    def summary(self) -> str:
        return self.s.summary

    def facts(self) -> list[tuple[str, str]]:
        return [("Size", self._size()), ("Where", self._where())]

    def parts(self) -> dict[str, Callable[[], str]]:
        return {
            CHANGE: self._change,
            REASON: self._reason,
            EVIDENCE: self._evidence,
            DOUBT: self._doubt,
            VERDICT: self._verdict,
        }

    def _size(self) -> str:
        if self.change is None:
            return f"not known: {_e(self.problem)}"
        return _e(self.change.size)

    def _where(self) -> str:
        if self.change is None:
            return _e(self.s.project or "unknown")
        paths = [f.path for f in self.change.files]
        both = os.path.commonpath(paths) if len(paths) > 1 else paths[0]
        return _e(" › ".join(x for x in (self.s.project, both) if x))

    # ---- the steps ---------------------------------------------------------------------------
    def _change(self) -> str:
        out: list[str] = []
        if self.change is None:
            return "".join([*out, self._card(f"<b>It cannot be shown:</b> {_e(self.problem)}")])
        if self.s.summary:
            out.append(f'<p style="margin-bottom:8px">{_e(self.s.summary)}</p>')
        c = look(self.p.dark, self.colours)
        rows = []
        for i, f in enumerate(self.change.files):
            folder, _, name = f.path.rpartition("/")
            status = f" {self._quiet(f.status)}" if f.status else ""
            rows.append(
                f'<tr><td style="padding-right:12px;padding-bottom:5px">'
                f"{self._link('file', i, f'<b>{_e(name)}</b>')}{status}<br/>"
                f"{self._quiet(_e(folder))}</td>"
                f'<td style="padding-right:8px;color:{c.plus}">+{f.added}</td>'
                f'<td style="color:{c.minus}">−{f.removed}</td></tr>'
            )
        out.append(f'<p style="margin-bottom:6px"><b>{_e(self.change.size)}</b></p>')
        out.append(f'<table cellspacing="0" cellpadding="0">{"".join(rows)}</table>')
        out.append(
            f'<p style="margin-top:8px">{self._quiet("The whole change is in the window beside:")} '
            f"{self._link('file', 0, 'show it')}</p>"
        )
        return "".join(out)

    def _reason(self) -> str:
        text = self.render(self.s.reason) if self.s.reason else self._quiet("No reason is given.")
        return self._card(text)

    def _points(self, points: Sequence[Point], role: str, word: str) -> list[str]:
        bar = MARKS[role][self.p.dark]
        out = []
        for n, p in enumerate(points, 1):
            said = f'<p style="margin:0;color:{bar}"><b>{word} {n}</b></p>{self.render(p.text)}'
            if p.place is not None:
                name = p.place.path.rpartition("/")[2]
                words = f"{name}, {p.place.words}" if p.place.side else name
                try:
                    if self.change is None:
                        raise PlaceError(self.problem)
                    self.change.rows_of(p.place)
                    at = self._link("place", f"{role}-{n}", f"Show {_e(words)} →")
                except PlaceError as exc:
                    at = self._quiet(f"{_e(words)}: it cannot be shown ({_e(exc)})")
                said += f'<p style="margin-top:6px;margin-bottom:0">{at}</p>'
            out.append(self._card(said, bar))
        return out

    def _evidence(self) -> str:
        out = [*self._points(self.s.evidence, EVIDENCE_ROLE, "Evidence")]
        if not self.s.evidence:
            out.append(self._card(self._quiet("No evidence is given.")))
        if self.s.checks:
            rows = "".join(
                f'<tr><td style="padding-right:12px;padding-bottom:5px">'
                f"<b>{'✓' if c.passed else '✗'} {_e(c.result)}</b></td>"
                f'<td style="padding-bottom:5px">{_e(c.name)}'
                + (f"<br/>{self._quiet(_e(c.detail))}" if c.detail else "")
                + "</td></tr>"
                for c in self.s.checks
            )
            out.append(
                '<p style="margin-top:4px;margin-bottom:4px"><b>Checks that were run</b></p>'
                f'<table cellspacing="0" cellpadding="0">{rows}</table>'
            )
        return "".join(out)

    def _doubt(self) -> str:
        out = [*self._points(self.s.doubt, DOUBT_ROLE, "Doubt")]
        if not self.s.doubt:
            out.append(self._card(self._quiet("No doubt is given. Do you have one?")))
        return "".join(out)

    def _verdict(self) -> str:
        size = f'<p style="margin-bottom:8px">{self._quiet(self._size())}</p>'
        out = [size, self._recommends()]
        if self.verdicts:
            out.append('<p style="margin-bottom:4px"><b>Verdicts so far</b></p>')
            for r in reversed(self.verdicts):
                when = str(r.get("at", ""))[:16].replace("T", " ")
                says = VERDICTS[r["verdict"]].past
                who = self._quiet(f"by {_e(r.get('reviewer', ''))}, {_e(when)}")
                said = f"<b>{says}</b> {who}"
                if self.change is not None and r.get("diff") != self.change.fingerprint:
                    said += f"<br/>{self._quiet('on another version of this change')}"
                if r.get("note"):
                    said += f"<br/>{_e(r['note'])}"
                out.append(self._card(said))
        return "".join(out)
