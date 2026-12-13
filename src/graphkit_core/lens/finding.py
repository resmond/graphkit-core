"""A finding judged step by step (D50): a member of a lens, its claim, the code, the doubt, the
person's verdict. The steps, orders and verdicts are ``review.kinds.FINDING``, the frame of the
pages is ``review.frame``; here is what a finding says at each step.
"""

from __future__ import annotations

from collections.abc import Callable

from graphkit_core.lens.page import answer_part, claim_words, evidence_part
from graphkit_core.lens.results import Results
from graphkit_core.review.frame import StepPage, _e
from graphkit_core.review.kinds import CLAIM, DOUBT, EVIDENCE, VERDICT
from graphkit_core.review.steps import Walk


class FindingPage(StepPage):
    def __init__(
        self,
        results: Results,
        uid: str,
        walk: Walk,
        render: Callable[[str], str],  # of our own Markdown, with its links and tables
        dark: bool = False,
        *,
        stale: bool = False,  # judged at another revision than the graph's
        no_code: str = "",  # why its code cannot be shown
        rule: str = "",  # ``rule_page``
        doubt: str = "",  # ``similar_page`` and ``doubt_page``
        back: str = "",  # the member whose similar claims led here
    ) -> None:
        super().__init__(walk, render, dark)
        self.results, self.uid, self.rec = results, uid, results.records[uid]
        self.stale, self.no_code, self.rule, self.doubt = stale, no_code, rule, doubt
        self.back = back if back in results.records else ""

    def title(self) -> str:
        return claim_words(self.rec)

    def facts(self) -> list[tuple[str, str]]:
        out = [("About", _e(self.rec.symbol))]
        if self.rec.file:
            out.append(("Where", self._where()))
        return [*out, ("Found by", _e(self.results.name))]

    def parts(self) -> dict[str, Callable[[], str]]:
        return {
            CLAIM: self._claim,
            EVIDENCE: self._evidence,
            DOUBT: lambda: self._top() + self.render(self.doubt),
            VERDICT: self._verdict,
        }

    # ---- the pieces --------------------------------------------------------------------------
    def _where(self) -> str:
        r = self.rec
        return f"{_e(r.file)}, lines {r.line} to {r.end}"

    def _top(self) -> str:
        """What it is about, at every step; and the way back from a similar claim."""
        out = ""
        if self.back:
            words = f"Back to {_e(self.results.records[self.back].symbol)}"
            out = f'<p style="margin-bottom:8px">{self._link("member", self.back, words)}</p>'
        where = f"<br/>{self._quiet(self._where())}" if self.rec.file else ""
        out += f'<p style="margin-bottom:8px"><b>{_e(self.rec.symbol)}</b>{where}</p>'
        if self.stale:
            words = "Judged at another revision than the graph's: the lines may have moved."
            out += f'<p style="margin-bottom:8px">{self._quiet(words)}</p>'
        return out

    def _claim(self) -> str:
        said = f'<p style="margin:0"><b>{_e(self.title())}</b></p>'
        rule = self.render(self.rule) if self.rule else ""
        return (
            self._top()
            + self._card(said, self.p.link)
            + self.render(answer_part(self.results, self.uid))
            + rule
        )

    def _evidence(self) -> str:
        if self.no_code:
            shown = f"<b>The code cannot be shown:</b> {_e(self.no_code)}"
        else:
            shown = (
                f"{self._quiet('The code is in the window beside, these lines shaded:')} "
                f"{self._link('code', 'show', 'show it')}"
            )
        lines = evidence_part(self.results, self.uid)
        named = (
            self.render(lines) if lines else self._card(self._quiet("The answer names no line."))
        )
        return f'{self._top()}{named}<p style="margin-top:8px">{shown}</p>'

    def _verdict(self) -> str:
        out = self._top() + self._recommends()
        review = self.results.reviews.get(self.uid)
        if review is None:
            return out
        by = f"by {review.reviewer}, " if review.reviewer else ""
        when = review.at[:16].replace("T", " ")
        past = self.kind.verdicts[review.verdict].past
        said = f"<b>{past}</b> {self._quiet(_e(by + when))}"
        if review.note:
            said += f"<br/>{_e(review.note)}"
        again = "You can judge it again. The later verdict counts; this one stays in the file."
        return (
            f'{out}<p style="margin-bottom:4px"><b>Judged already</b></p>{self._card(said)}'
            f"<p>{self._quiet(again)}</p>"
        )
