"""What the Lenses panel says, as one Markdown page: about the picked lens, or about the picked
member (the model's answer with the person's corrections, its evidence, its rule, the doubt):
``finding`` puts those on the pages of its steps. A host only renders them."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from graphkit_core.exhibit.page import event_url, visible
from graphkit_core.lens.doubt import PROSE, Doubts, Other, evidence_lines
from graphkit_core.lens.results import Result, Results, commit_of
from graphkit_core.lens.rules import Rule
from graphkit_core.lens.similar import MOST, RULE, Similar
from graphkit_core.projection.tree import escape

LONG = 60  # characters: a longer value gets a paragraph, not a table cell
LEAD = "summary"  # the answer's field that is read first, as plain text
LISTED = "evidence"  # shown as a list
OWN = {"confidence": "Its own confidence"}  # what it says of itself is no measure of doubt
WORDS = {
    "unreviewed": "Not reviewed yet",
    "accepted": "Accepted",
    "corrected": "Corrected",
    "rejected": "Rejected",
}
EARLIER = "Earlier verdicts on similar claims"  # a heading of the doubt step
DOUBT = "Doubt"
RULE_HEAD = "The rule"  # how the rule's part of the page begins
CLAIM_LENGTH = 110  # characters of the claim in one line
SAYS = {  # fields whose values make a sentence; any other is said as "name: value"
    "directness": {"direct": "directly", "indirect": "indirectly"},
    "conditional": {"always": "always", "some-paths": "on some paths"},
}


def _plain(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None or value == [] or value == "":
        return "nothing"
    if isinstance(value, list | tuple):
        return ", ".join(_plain(v) for v in value)
    if isinstance(value, Mapping):
        return ", ".join(f"{k}: {_plain(v)}" for k, v in value.items())
    return str(value)


def _cell(value: Any) -> str:
    return escape(" ".join(_plain(value).split()))


def _name(key: str) -> str:
    return escape(key.replace("_", " ").replace("-", " ").capitalize())


def lens_page(title: str, description: str, members: int, results: Results | None) -> str:
    """The picked lens: what it selects, how far the review is, and how often the model was
    right."""
    out = [f"## {escape(title)}"]
    if description.strip():
        out.append(escape(description.strip()))
    out.append(f"**{members} member{'' if members == 1 else 's'}.** Pick one to read its answer.")
    if results is not None:
        counts = results.counts()
        rows = [f"| {WORDS[s]} | {n} |" for s, n in counts.items()]
        out.append("\n".join(["| Answers in the whole run | |", "|---|---|", *rows]))
        p = results.precision()
        if p["reviewed"]:
            out.append(
                f"Of the {p['reviewed']} reviewed, **{p['strict']:.0%}** were right as they "
                f"stood, and {p['lenient']:.0%} counting those that needed a correction."
            )
        out.append(f"*Results: {escape(results.name)}*")
    return "\n\n".join(out) + "\n"


def combined_page(titles: list[str], members: int, how: str) -> str:
    """Several picked lenses: which, and how many nodes they have together."""
    every = "in all of them" if how == "all" else "in any of them"
    lines = "\n".join(f"- {escape(t)}" for t in titles)
    return f"## {len(titles)} lenses\n\n{lines}\n\n**{members} members** {every}.\n"


def _listed(value: Any) -> str:
    """A list as it is said: a, b and c."""
    if not isinstance(value, list) or len(value) < 2:
        return _plain(value)
    return f"{_plain(value[:-1])} and {_plain(value[-1])}"


def claim_line(rec: Result) -> str:
    """The claim in one short line of plain text, from the model's own answer: what a verdict is
    about, to stand just above the buttons that give one."""
    answer = {k: v for k, v in rec.answer.items() if k not in PROSE}
    if not rec.answer:
        return "Claim: none, the model gave no usable answer"
    said = []
    if "mutates" in answer:
        own, via = answer.pop("mutates"), answer.pop("mutates_via", None)
        none = answer.get("directness") == "none"
        said.append(f"changes {_listed(own)}" + (" itself" if via and not own else ""))
        if via:
            said.append(f"through what it calls: {_listed(via)}")
        if none:
            del answer["directness"]
        if none or not (own or via):
            answer.pop("conditional", None)  # nothing happens: not on some paths either
    for key, value in answer.items():
        words = SAYS.get(key, {}).get(value) if isinstance(value, str) else None
        said.append(words or f"{key.replace('_', ' ').replace('-', ' ')}: {_plain(value)}")
    if not said:
        said = [_plain(rec.answer.get(LEAD))]
    text = " ".join(visible(" ".join(f"Claim: {', '.join(said)}".split())).split())
    return text if len(text) <= CLAIM_LENGTH else text[: CLAIM_LENGTH - 3].rstrip() + "..."


def rule_page(rule: Rule, opened: bool) -> str:
    """The rule beside the claim: folded to one line until the person opens it."""
    if not rule.text:
        return f"*{escape(visible(rule.why))}*"
    link = f"[{'Hide' if opened else 'Show'} the rule]({event_url('rule', 'toggle')})"
    head = f"**{RULE_HEAD}** this claim is judged by ({escape(visible(rule.name))}): {link}"
    if not opened:
        return head
    out = [head, "*What the model was told, as it was written:*", _as_written(rule.text)]
    if rule.left_out:
        names = ", ".join(escape(visible(n)) for n in rule.left_out)
        out.append(f"*Left out, as they name no field of the claim: {names}*")
    out.append("*End of the rule.*")
    return "\n\n".join(out)


_STARTS = re.compile(r"^(\s*([-*+#>|{}]|\d+[.)])|\s*$)")  # a line that does not go on from the last


def _as_written(text: str) -> str:
    """Text shown literally. Only the lines that were broken for a fixed width are joined, so that
    it fits the panel."""
    out: list[str] = []
    fenced = False
    for line in text.splitlines():
        fence = line.lstrip().startswith(("```", "~~~"))
        if out and out[-1].strip() and not (_STARTS.match(line) or fenced or fence):
            if not out[-1].lstrip().startswith(("#", "```", "~~~")):
                out[-1] += " " + line.strip()
                continue
        fenced = fenced != fence
        out.append(line.rstrip())
    blocks: list[list[str]] = [[]]
    for line in out:
        if line.strip():
            body = line.expandtabs(4)
            indent = "\u00a0" * (len(body) - len(body.lstrip()))
            shown = re.sub(r"([~=])", r"\\\1", escape(visible(body.strip())))
            blocks[-1].append(indent + shown.replace("&", "&amp;"))
        elif blocks[-1]:
            blocks.append([])
    return "\n\n".join("\\\n".join(b) for b in blocks if b)


def similar_page(found: Similar) -> str:
    """Verdicts already given on similar claims, each a link to its member."""
    out = [f"### {EARLIER}"]
    if not found.total:
        out.append("None in this collection yet.")
    else:
        counts = ", ".join(f"{n} {v}" for v, n in sorted(found.verdicts.items()))
        more = f" The {len(found.shown)} nearest are listed." if found.total > MOST else ""
        out.append(f"**{counts}.**{more}")
        items = []
        for e in found.shown:
            link = f"[{escape(visible(e.record.symbol))}]({event_url('member', e.record.uid)})"
            line = f"- {link}: **{e.review.verdict}**"
            if e.review.corrected:
                line += f" ({_cell(e.review.corrected)})"
            if e.differs:
                line += f". Its answer had {_cell(e.differs)}"
            if note := " ".join(visible(e.review.note).split()):
                line += f". Note: {escape(note)}"
            items.append(line)
        out.append("\n".join(items))
    out.append(f"*{RULE}*")
    return "\n\n".join(out)


def claim_words(rec: Result) -> str:
    """The same claim where the word itself is said already."""
    words = claim_line(rec).partition(": ")[2]
    return words[:1].upper() + words[1:]


def answer_part(results: Results, uid: str) -> str:
    """The claim in full: the model's answer, a corrected field beside what the model said."""
    rec, fields = results.records[uid], results.fields(uid)

    def shown(key: str) -> str:
        text = _cell(fields[key])
        if key in rec.answer and rec.answer[key] != fields[key]:
            text = f"**{text}** (the model said: {_cell(rec.answer[key])})"
        return text

    out = [shown(LEAD)] if fields.get(LEAD) else []
    rest = [k for k in fields if k not in (LEAD, LISTED)]
    short = [k for k in rest if len(_plain(fields[k])) <= LONG]
    if short:
        rows = [f"| {OWN.get(k) or _name(k)} | {shown(k)} |" for k in short]
        out.append("\n".join(["| The model's answer | |", "|---|---|", *rows]))
    out += [f"**{_name(k)}:** {shown(k)}" for k in rest if k not in short]
    if rec.problems:
        out.append("**Problems:** " + ", ".join(map(_cell, rec.problems)))
    return "\n\n".join(out)


def evidence_part(results: Results, uid: str) -> str:
    """The lines the answer names, each a link to its code ("": it names none)."""
    rec, proof = results.records[uid], results.fields(uid).get(LISTED)
    if not proof:
        return ""
    places = {e.text: e for e in evidence_lines(rec)}

    def item(value: Any) -> str:
        e = places.get(" ".join(str(value).split()))
        if e is None or not e.first or e.file != rec.file:
            return f"- {_cell(value)}"
        span = f"{e.first}-{e.last}" if e.last > e.first else f"{e.first}"
        return f"- [{_cell(value)}](ev:lines:{span})"

    return "\n".join(map(item, proof if isinstance(proof, list | tuple) else [proof]))


def doubt_page(found: Doubts, left_out: Sequence[str] = (), unticked: int = 0) -> str:
    """The doubt, as stated reasons: what is wrong with the evidence, who answers differently and
    how, who says the same, and who says nothing."""
    out = [f"### {DOUBT}"]
    if found.evidence:
        out.append("\n".join(f"- {escape(reason)}" for reason in found.evidence))
    for o in found.differing:
        rows = [
            f"| {_name(d.field)} | {_cell(d.theirs)} | {_cell(d.ours)} |" for d in o.differences
        ]
        out.append(f"**{escape(o.opinion.name)} answers differently**{_judged(o)}")
        out.append("\n".join(["| | It says | The claim |", "|---|---|---|", *rows]))
    same = found.agreeing
    if same:
        names = ", ".join(f"{escape(o.opinion.name)}{_judged(o)}" for o in same)
        out.append(
            f"**Says the same:** {names}. That is not proof: models often make the same mistake."
        )
    for o in found.silent:
        out.append(f"{escape(o.opinion.name)} {escape(o.silent)}.")
    if not found.others:
        why = "all are unticked" if unticked else "there is no other collection of this job"
        out.append(f"No other opinions: {why}.")
    elif not found.evidence and not found.differing:
        out.append("No reason for doubt was found. That does not make the claim right.")
    if left_out:
        out.append(
            "*Left out, as they do not say what made them: "
            + ", ".join(escape(n) for n in left_out)
            + "*"
        )
    return "\n\n".join(out)


def _judged(o: Other) -> str:
    if not o.other_revision:
        return ""
    return f" (judged at another revision, {escape(commit_of(o.other_revision))})"
