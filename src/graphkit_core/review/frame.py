"""The frame of a review's pages, the same for every kind (D50): the introduction card with its two
orders, each step's head, cards, links, and what stands at the verdict. A kind's own page says what
is in it. HTML for a simple page widget; what comes from a file goes through ``_e`` or ``render``.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from graphkit_core.exhibit.change_page import look
from graphkit_core.exhibit.page import event_url, visible
from graphkit_core.review.steps import INTRO, Walk

PROVISIONAL = "This way of showing a review is provisional."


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


class StepPage:
    """``page()`` for the step a walk is at. A kind gives ``title``, ``summary``, ``facts`` and
    ``parts``."""

    def __init__(self, walk: Walk, render: Callable[[str], str], dark: bool = False) -> None:
        self.walk, self.kind, self.render, self.p = walk, walk.kind, render, paper(dark)

    # ---- a kind's own ------------------------------------------------------------------------
    def title(self) -> str:
        raise NotImplementedError

    def summary(self) -> str:
        return ""

    def facts(self) -> Sequence[tuple[str, str]]:
        """Rows of the introduction's card: what it is, in HTML."""
        return ()

    def parts(self) -> Mapping[str, Callable[[], str]]:
        """What each step says below its head."""
        raise NotImplementedError

    # ---- the page ----------------------------------------------------------------------------
    def page(self) -> str:
        at = self.walk.at
        body = self._intro() if at == INTRO else self._head() + self.parts()[at]()
        return f'<body bgcolor="{self.p.back}" style="color:{self.p.text}">{body}</body>'

    # ---- the pieces --------------------------------------------------------------------------
    def _head(self) -> str:
        w, asks = self.walk, self.kind.questions[self.walk.at]
        return (
            f'<p style="margin:0;color:{self.p.quiet}">Step {w.number} of {len(w.steps)}: '
            f"{w.at}</p>"
            f'<p style="margin-top:2px;margin-bottom:8px;font-size:large"><b>{asks}</b></p>'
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

    def _intro(self) -> str:
        w, kind, says = self.walk, self.kind, self.summary()
        card = (
            f'<p style="margin:0;color:{self.p.quiet}">You judge a {kind.subject}</p>'
            f'<p style="margin-top:4px;margin-bottom:6px;font-size:x-large">'
            f"<b>{_e(self.title())}</b></p>"
            + (f'<p style="margin-bottom:4px">{_e(says)}<br/></p>' if says else "")
            + self._rows(
                [
                    ("Question", f"<b>{kind.asks}</b>"),
                    *self.facts(),
                    ("Your verdict", kind.effect),
                ]
            )
        )
        orders = "".join(
            f'<p style="margin-top:4px;margin-bottom:0"><b>{order.capitalize()}</b>'
            f"{' (picked)' if order == w.order else ''}<br/>{kind.about[order]}<br/>"
            + self._quiet(" → ".join(steps))
            + "</p>"
            for order, steps in kind.orders.items()
        )
        return (
            self._card(card)
            + f'<p style="margin-top:2px;margin-bottom:2px"><b>Choose your order</b> '
            f"{self._quiet('You can change it at any step.')}</p>"
            + orders
            + f'<p style="margin-top:12px;font-size:small;color:{self.p.quiet}">{PROVISIONAL}</p>'
        )

    def _recommends(self) -> str:
        """At the verdict: what was not seen, and what a verdict does."""
        out = ""
        if missed := self.walk.not_seen:
            links = ", ".join(self._link("step", s, f"<b>{s}</b>") for s in missed)
            out = f'<p style="margin-bottom:8px">You have not seen: {links}</p>'
        return f'{out}<p style="margin-bottom:8px">{self.kind.recommends}</p>'
