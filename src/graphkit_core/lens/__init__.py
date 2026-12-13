"""Lenses (L3, decision D26; no Qt): results collections read as an overlay, their reviews,
and named selections of nodes that combine."""

from graphkit_core.lens.doubt import beside, doubts, evidence_lines, most_doubtful, opinions
from graphkit_core.lens.exhibits import first_evidence, result_exhibit
from graphkit_core.lens.format import Lens, LensError, LensStore, Membership, combine, members
from graphkit_core.lens.overlay import memberships, overlay_values
from graphkit_core.lens.page import (
    VERDICTS,
    claim_line,
    combined_page,
    doubt_page,
    lens_page,
    member_page,
    rule_page,
    similar_page,
    verdict_line,
)
from graphkit_core.lens.results import Result, Results, ResultsError, Review, find_run, runs_in
from graphkit_core.lens.rules import Rule, rule_of
from graphkit_core.lens.similar import Similar, alike, similar
from graphkit_core.lens.steps import Steps

__all__ = [
    "Lens",
    "LensError",
    "LensStore",
    "Membership",
    "Result",
    "Results",
    "ResultsError",
    "Rule",
    "Similar",
    "Steps",
    "VERDICTS",
    "alike",
    "beside",
    "claim_line",
    "doubt_page",
    "doubts",
    "evidence_lines",
    "first_evidence",
    "most_doubtful",
    "opinions",
    "result_exhibit",
    "Review",
    "combine",
    "combined_page",
    "find_run",
    "lens_page",
    "member_page",
    "members",
    "memberships",
    "overlay_values",
    "rule_of",
    "rule_page",
    "runs_in",
    "similar",
    "similar_page",
    "verdict_line",
]
