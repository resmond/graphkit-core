"""What the Lenses panel says, as one Markdown page: about the picked lens, or about the picked
member (the model's answer, the person's corrections and verdict). A host only renders it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from graphkit_core.lens.results import Results
from graphkit_core.projection.tree import escape

LONG = 60  # characters: a longer value gets a paragraph, not a table cell
LEAD = "summary"  # the answer's field that is read first, as plain text
LISTED = "evidence"  # shown as a list
WORDS = {
    "unreviewed": "Not reviewed yet",
    "accepted": "Accepted",
    "corrected": "Corrected",
    "rejected": "Rejected",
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


def member_page(results: Results, uid: str, stale: bool = False) -> str:
    """One member: where it is, the model's answer (a corrected field beside what the model
    said), and the latest verdict."""
    rec = results.records[uid]
    fields, review = results.fields(uid), results.reviews.get(uid)

    def shown(key: str) -> str:
        text = _cell(fields[key])
        if key in rec.answer and rec.answer[key] != fields[key]:
            text = f"**{text}** (the model said: {_cell(rec.answer[key])})"
        return text

    out = [f"## {escape(rec.symbol)}"]
    if rec.file:
        out.append(f"{escape(rec.file)}, lines {rec.line} to {rec.end}")
    if stale:
        out.append("*Judged at another revision than the graph's: the lines may have moved.*")
    if fields.get(LEAD):
        out.append(shown(LEAD))
    rest = [k for k in fields if k not in (LEAD, LISTED)]
    short = [k for k in rest if len(_plain(fields[k])) <= LONG]
    if short:
        rows = [f"| {_name(k)} | {shown(k)} |" for k in short]
        out.append("\n".join(["| The model's answer | |", "|---|---|", *rows]))
    out += [f"**{_name(k)}:** {shown(k)}" for k in rest if k not in short]
    if fields.get(LISTED):
        proof = fields[LISTED]
        items = proof if isinstance(proof, list | tuple) else [proof]
        out.append(f"**{_name(LISTED)}**")
        out.append("\n".join(f"- {_cell(i)}" for i in items))
    if rec.problems:
        out.append("**Problems:** " + ", ".join(map(_cell, rec.problems)))
    verdict = f"**Your review:** {WORDS[results.state(uid)].lower()}"
    if review is not None:
        by = f" by {escape(review.reviewer)}" if review.reviewer else ""
        verdict += f"{by}, {escape(review.at[:10])}"
    out.append(verdict)
    if review is not None and review.note:
        out.append(escape(review.note))
    return "\n\n".join(out) + "\n"
