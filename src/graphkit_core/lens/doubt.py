"""Doubt about a model's answer, as stated reasons (no Qt): who answered differently, on what, and
what is wrong with its evidence. Shown after the claim and its code (guided review, D41).

Nothing here is a probability. The model's own *confidence* is never used: on real runs it was
"high" for wrong answers too. Agreement is not proof either: models are trained on much the same
text and make the same mistakes, so a claim that nobody doubts still wants a look now and then.

**Who counts as another opinion** (``opinions``). The results collections beside the picked one
that did the same job and answered for some of the same nodes. What a collection is comes from its
records' provenance (job, prompt, model), never from its folder's name. Several runs of one model
are not several opinions, so each model has one: the run with the picked run's prompt if there is
one, else its latest. All static analyses together are one, the latest. The picked run's own model
has none. A collection that does not say what made it, or that mixes several, is left out, and
named.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any

from graphkit_core.lens.results import (
    RECORDS,
    Result,
    Results,
    ResultsError,
    runs_in,
    same_revision,
)

PROSE = ("summary", "evidence", "confidence")  # not compared: words, places, self-judgement
STATIC = "static analysis"
_LINE = re.compile(r"^(?P<file>.+?):(?P<first>\d+)(?:-(?P<last>\d+)|:\d+)?$")


@dataclass(frozen=True)
class Maker:
    """What made a collection: its ``key`` (one opinion each), a short name, and the prompt."""

    key: str
    name: str
    prompt: str = ""
    prompt_sha: str = ""


@dataclass(frozen=True)
class Opinion:
    """Another collection that answers the same question."""

    maker: Maker
    results: Results = field(repr=False)

    @property
    def key(self) -> str:
        return self.maker.key

    @property
    def name(self) -> str:
        return self.maker.name

    @property
    def title(self) -> str:
        """For people: who, with which prompt, in which collection."""
        prompt = f", {self.maker.prompt.removesuffix('.md')}" if self.maker.prompt else ""
        return f"{self.name}{prompt} ({self.results.name})"


def model_name(model: str) -> str:
    """A model's short name: a local file's own name, without its part number and ending."""
    name = PurePath(model).name if "/" in model else model
    return re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", name)


def maker_of(results: Results) -> Maker | None:
    """What made a collection, when all its records agree on it."""
    seen = set()
    for rec in results.records.values():
        p = rec.provenance
        if p.get("model"):
            model = str(p["model"])
            prompt = (str(p.get("prompt") or ""), str(p.get("prompt_sha") or ""))
            seen.add(Maker(model, model_name(model), *prompt))
        elif str(p.get("route") or "").startswith("static"):
            seen.add(Maker(STATIC, STATIC))
        else:
            return None
        if len(seen) > 1:
            return None
    return seen.pop() if seen else None


def _age(results: Results) -> tuple[float, str]:
    """For the latest of several: when its records were written, then its name."""
    try:
        return (results.run_dir / RECORDS).stat().st_mtime, results.name
    except OSError:
        return 0.0, results.name


def opinions(picked: Results, others: Iterable[Results]) -> tuple[list[Opinion], list[str]]:
    """The other opinions on ``picked``'s answers, one a maker, by name; and the names of the
    collections of the same job that were left out because they do not say who made them."""
    mine = maker_of(picked)
    runs: dict[str, list[tuple[Maker, Results]]] = {}
    unknown: list[str] = []
    for other in others:
        if other.run_dir.resolve() == picked.run_dir.resolve() or _jobs(other) != _jobs(picked):
            continue
        if not picked.records.keys() & other.records.keys():
            continue
        maker = maker_of(other)
        if maker is None:
            unknown.append(other.name)
        elif mine is None or maker.key != mine.key:
            runs.setdefault(maker.key, []).append((maker, other))
    found = []
    for several in runs.values():
        same = [
            (m, r)
            for m, r in several
            if mine is not None and m.prompt_sha and m.prompt_sha == mine.prompt_sha
        ]
        maker, best = max(same or several, key=lambda run: _age(run[1]))
        found.append(Opinion(maker, best))
    return sorted(found, key=lambda o: (o.key == STATIC, o.name.lower())), sorted(unknown)


def beside(picked: Results) -> list[Results]:
    """The results collections in the picked one's own folder; one that cannot be read is none."""
    out = []
    for run in runs_in([picked.run_dir.parent]):
        if run.resolve() != picked.run_dir.resolve():
            try:
                out.append(Results(run))
            except (ResultsError, OSError, ValueError):
                continue
    return out


def _jobs(results: Results) -> set[str]:
    return {r.job for r in results.records.values()}


# ---- the reasons -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Difference:
    """One field another opinion answers differently."""

    field: str
    ours: Any
    theirs: Any


@dataclass(frozen=True)
class Other:
    """What one other opinion says about one node: the differences, or why there is nothing to
    compare (``silent``)."""

    opinion: Opinion
    differences: tuple[Difference, ...] = ()
    silent: str = ""
    other_revision: str = ""  # it was judged at another revision than ours


@dataclass(frozen=True)
class EvidenceLine:
    """A place an answer points at, read from its text. ``inside``: in the function's lines."""

    text: str
    file: str = ""
    first: int = 0
    last: int = 0
    inside: bool = False


@dataclass(frozen=True)
class Doubts:
    evidence: tuple[str, ...]  # what is wrong with the answer's own evidence
    others: tuple[Other, ...]

    @property
    def differing(self) -> tuple[Other, ...]:
        return tuple(o for o in self.others if o.differences)

    @property
    def agreeing(self) -> tuple[Other, ...]:
        return tuple(o for o in self.others if not o.differences and not o.silent)

    @property
    def silent(self) -> tuple[Other, ...]:
        return tuple(o for o in self.others if o.silent)

    @property
    def weight(self) -> tuple[int, int]:
        """To order by: how many reasons there are (each opinion that differs is one), then how
        many fields they are about. Not a probability."""
        fields = sum(len(o.differences) for o in self.others)
        return len(self.evidence) + len(self.differing), fields


def evidence_lines(rec: Result) -> list[EvidenceLine]:
    """The lines an answer names as its evidence (``file:12``, ``file:12-15``)."""
    named = rec.answer.get("evidence")
    if not isinstance(named, list | tuple):
        named = [named] if named else []
    out = []
    for item in named:
        text = " ".join(str(item).split())
        m = _LINE.match(text)
        if m is None or int(m["first"]) < 1:
            out.append(EvidenceLine(text))
            continue
        first = int(m["first"])
        last = max(int(m["last"] or first), first)
        inside = m["file"] == rec.file and rec.line <= first and last <= (rec.end or rec.line)
        out.append(EvidenceLine(text, m["file"], first, last, inside))
    return out


def doubts(picked: Results, uid: str, others: Sequence[Opinion]) -> Doubts:
    """The reasons to doubt the model's answer for ``uid``."""
    rec = picked.records[uid]
    return Doubts(tuple(_evidence(rec)), tuple(_compared(rec, o) for o in others))


def _evidence(rec: Result) -> list[str]:
    if "evidence" not in rec.answer:  # this job asks for none
        return []
    lines = evidence_lines(rec)
    if not lines:
        found = [v for k, v in rec.answer.items() if k not in PROSE and isinstance(v, list)]
        if found and not any(found):  # it says there is nothing: no line to name
            return []
        return ["The answer names no line of code as its evidence."]
    out = []
    for e in lines:
        if not e.first:
            out.append(f"Its evidence {e.text!r} is not a place in a file.")
        elif not e.inside:
            out.append(f"Its evidence {e.text} is outside the function.")
    return out


def _same(a: Any, b: Any) -> bool:
    """Equal, where a list's order says nothing."""
    if isinstance(a, list | tuple) and isinstance(b, list | tuple):
        return sorted(map(str, a)) == sorted(map(str, b))
    return a == b


def _compared(rec: Result, opinion: Opinion) -> Other:
    theirs = opinion.results.records.get(rec.uid)
    if theirs is None:
        return Other(opinion, silent="was not asked about this one")
    if not theirs.answer or not rec.answer:
        return Other(opinion, silent="gave no usable answer")
    both = [k for k in rec.answer if k in theirs.answer and k not in PROSE]
    if not both:
        return Other(opinion, silent="answered other questions")
    differences = tuple(
        Difference(k, rec.answer[k], theirs.answer[k])
        for k in both
        if not _same(rec.answer[k], theirs.answer[k])
    )
    elsewhere = "" if same_revision(theirs.revision, rec.revision) else theirs.revision
    return Other(opinion, differences, other_revision=elsewhere)


def most_doubtful(picked: Results, uids: Iterable[str], others: Sequence[Opinion]) -> list[str]:
    """``uids``, those with the most reasons for doubt first; equal ones keep their order."""
    weights: Mapping[str, tuple[int, int]] = {
        uid: doubts(picked, uid, others).weight for uid in uids if uid in picked.records
    }
    return sorted(uids, key=lambda uid: weights.get(uid, (-1, 0)), reverse=True)
