"""What the review panel says at each step, as HTML for a simple page widget (D45).

The frame around it is ours; what the review file says goes through ``render``, the host's own safe
Markdown (no HTML, no pictures, no links of its own), so text in the file can neither act nor look
like a part of the panel. Links are ``ev:<kind>:<id>`` (``exhibit.page.event_of``): ``file`` and a
number, ``place`` and ``evidence-1``, ``step`` and its name.
"""

from __future__ import annotations

import html
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from graphkit_core.exhibit.change import Change
from graphkit_core.exhibit.change_page import MARKS, STANDARD, look
from graphkit_core.exhibit.model import DOUBT as DOUBT_ROLE
from graphkit_core.exhibit.model import EVIDENCE as EVIDENCE_ROLE
from graphkit_core.exhibit.page import event_url, visible
from graphkit_core.exhibit.places import PlaceError
from graphkit_core.review.steps import (
    ABOUT,
    CHANGE,
    DOUBT,
    EVIDENCE,
    INTRO,
    ORDERS,
    REASON,
    VERDICT,
    Walk,
)
from graphkit_core.review.subject import Point, ProposedChange
from graphkit_core.review.verdicts import VERDICTS

PROVISIONAL = "This way of showing a review is provisional."
RECOMMENDS = "Your verdict is a recommendation. Nothing is merged."
_TICK, _CROSS = "\u2713", "\u2717"
ASKS = {
    CHANGE: "What would change?",
    REASON: "Why should it change?",
    EVIDENCE: "What supports it?",
    DOUBT: "What speaks against it?",
    VERDICT: "What do you recommend?",
}


@dataclass(frozen=True)
class Paper:
    """The page's colours."""

    back: str
    text: str
    quiet: str
    link: str
    card: str
    dark: bool


def paper(dark: bool) -> Paper:
    c = look(dark)
    return Paper(c.page.back, c.page.text, c.page.number, c.page.link, c.head, dark)


def _e(text: object) -> str:
    return html.escape(visible(" ".join(str(text).split())))


class ReviewPage:
    """``page()`` for the step a walk is at."""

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
        self.s, self.change, self.walk, self.render = subject, change, walk, render
        self.p, self.problem, self.verdicts = paper(dark), problem, verdicts
        self.colours = colours

    def page(self) -> str:
        parts = {
            INTRO: self._intro,
            CHANGE: self._change,
            REASON: self._reason,
            EVIDENCE: self._evidence,
            DOUBT: self._doubt,
            VERDICT: self._verdict,
        }
        body = parts[self.walk.at]()
        return f'<body bgcolor="{self.p.back}" style="color:{self.p.text}">{body}</body>'

    # ---- the pieces --------------------------------------------------------------------------
    def _head(self) -> str:
        w = self.walk
        return (
            f'<p style="margin:0;color:{self.p.quiet}">Step {w.number} of {len(w.steps)}: '
            f"{w.at}</p>"
            f'<p style="margin-top:2px;margin-bottom:8px;font-size:large"><b>{ASKS[w.at]}</b></p>'
        )

    def _card(self, inner: str, bar: str = "") -> str:
        side = f'<td width="5" bgcolor="{bar}"></td>' if bar else ""
        return (
            '<table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:10px"><tr>'
            f'{side}<td bgcolor="{self.p.card}" style="padding:10px">{inner}</td></tr></table>'
        )

    def _link(self, kind: str, ident: object, words: str) -> str:
        return (
            f'<a href="{event_url(kind, str(ident))}" '
            f'style="color:{self.p.link};text-decoration:none">{words}</a>'
        )

    def _quiet(self, words: str) -> str:
        return f'<span style="color:{self.p.quiet}">{words}</span>'

    def _rows(self, rows: Sequence[tuple[str, str]]) -> str:
        cells = "".join(
            f'<tr><td style="padding-right:14px;padding-bottom:4px">{self._quiet(a)}</td>'
            f'<td style="padding-bottom:4px">{b}</td></tr>'
            for a, b in rows
        )
        return f'<table cellspacing="0" cellpadding="0">{cells}</table>'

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
    def _intro(self) -> str:
        s, w = self.s, self.walk
        card = (
            f'<p style="margin:0;color:{self.p.quiet}">You judge a {s.kind}</p>'
            f'<p style="margin-top:4px;margin-bottom:6px;font-size:x-large">'
            f"<b>{_e(s.title)}</b></p>"
            + (f'<p style="margin-bottom:4px">{_e(s.summary)}<br/></p>' if s.summary else "")
            + self._rows(
                [
                    ("Question", f"<b>{s.asks}</b>"),
                    ("Size", self._size()),
                    ("Where", self._where()),
                    ("Your verdict", "A recommendation. Nothing is merged."),
                ]
            )
        )
        orders = "".join(
            f'<p style="margin-top:4px;margin-bottom:0"><b>{order.capitalize()}</b>'
            f"{' (picked)' if order == w.order else ''}<br/>{ABOUT[order]}<br/>"
            + self._quiet(" → ".join(steps))
            + "</p>"
            for order, steps in ORDERS.items()
        )
        return (
            self._card(card)
            + f'<p style="margin-top:2px;margin-bottom:2px"><b>Choose your order</b> '
            f"{self._quiet('You can change it at any step.')}</p>"
            + orders
            + f'<p style="margin-top:12px;font-size:small;color:{self.p.quiet}">{PROVISIONAL}</p>'
        )

    def _change(self) -> str:
        out = [self._head()]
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
        return self._head() + self._card(text)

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
        out = [self._head(), *self._points(self.s.evidence, EVIDENCE_ROLE, "Evidence")]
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
        out = [self._head(), *self._points(self.s.doubt, DOUBT_ROLE, "Doubt")]
        if not self.s.doubt:
            out.append(self._card(self._quiet("No doubt is given. Do you have one?")))
        return "".join(out)

    def _verdict(self) -> str:
        out = [self._head()]
        size = f"<br/>{self._quiet(self._size())}"
        out.append(self._card(f"<b>{_e(self.s.title)}</b>{size}"))
        if missed := self.walk.not_seen:
            links = ", ".join(self._link("step", s, f"<b>{s}</b>") for s in missed)
            out.append(f'<p style="margin-bottom:8px">You have not seen: {links}</p>')
        out.append(f'<p style="margin-bottom:8px">{RECOMMENDS}</p>')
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
