"""A results collection and its reviews (no Qt): a model job's answers, one per node, read as
an overlay, with the person's verdicts on them (decision D26).

A **results collection** is a run directory of a model job (``records.jsonl``): one record per
target node, with its ``uid``, the answer fields (``answer``), where it is (``file``, ``line``,
``end``, ``qname``) and its provenance (job, prompt and pack hashes, the project revision it was
judged at). The run's output is never edited.

A **review record** is one verdict on one record, by a person: ``accepted``, ``rejected`` or
``corrected`` (with the fields that should have been different), with a note. Review records
are JSONL files, read from:

- ``review.jsonl`` beside the records (a hand check's score);
- ``<run>/reviews/<job>/*.jsonl`` (the default place new verdicts are written);
- ``<reviews dir>/<job>/*.jsonl`` when the source names a reviews folder (codegraph's
  ``annotations/reviews/``), where new verdicts are then written instead.

The latest verdict per uid (by its ``at`` time) is the node's **review state**; without one it
is ``unreviewed``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from graphkit_core.perspective.format import OPERATORS
from graphkit_core.perspective.resolve import _holds

RECORDS = "records.jsonl"
SCORED = "review.jsonl"  # a hand check's verdicts, beside the records
REVIEWS = "reviews"  # the default folder for new verdicts, in the run directory
VERDICTS = ("accepted", "rejected", "corrected")
STATES = ("unreviewed", *VERDICTS)
REVIEW_FILTERS = ("accepted", "not-rejected", "any")
FIELD_KEYS = ("mutates", "directness", "conditional", "summary", "evidence", "confidence")

# what source lines a record's anchor hashes: (file, revision) -> the file's lines, or None
SourceLines = Callable[[str, str], list[str] | None]


class ResultsError(ValueError):
    """A results collection, condition or review that cannot be used, with what is wrong."""


@dataclass(frozen=True)
class Result:
    uid: str
    symbol: str
    job: str
    revision: str
    answer: Mapping[str, Any]  # empty when the model gave no usable answer
    file: str = ""
    line: int = 0
    end: int = 0
    provenance: Mapping[str, Any] = field(default_factory=dict)
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Review:
    uid: str
    verdict: str
    corrected: Mapping[str, Any]
    reviewer: str
    note: str
    at: str


def check_where(conds: Any, where: str = "where") -> None:
    """Conditions on answer fields, in the perspectives' ``where`` form (ResultsError if not)."""
    if not isinstance(conds, Mapping):
        raise ResultsError(f"{where}: a table of field conditions, e.g. {{directness = 'direct'}}")
    for name, cond in conds.items():
        if isinstance(cond, Mapping):
            if len(cond) != 1 or next(iter(cond)) not in OPERATORS:
                raise ResultsError(f"{where}.{name}: one operator of {', '.join(OPERATORS)}")
            op, arg = next(iter(cond.items()))
            if op == "in" and not isinstance(arg, list):
                raise ResultsError(f"{where}.{name}.in: a list")
            if op == "exists" and not isinstance(arg, bool):
                raise ResultsError(f"{where}.{name}.exists: true or false")


def matches(conds: Mapping[str, Any] | None, fields: Mapping[str, Any]) -> bool:
    """Whether every condition holds. A list field (``mutates = ["objects", "links"]``) holds a
    plain value it contains, and ``{in = [...]}`` when any of its items is listed."""
    for name, cond in (conds or {}).items():
        value = fields.get(name)
        if isinstance(value, list):
            if not isinstance(cond, Mapping):
                if cond not in value:
                    return False
                continue
            op, arg = next(iter(cond.items()))
            if op == "in":
                if not set(map(str, value)) & set(map(str, arg)):
                    return False
                continue
            if op == "contains":
                if not any(str(arg) in str(v) for v in value):
                    return False
                continue
        if not _holds(cond, fields, name):
            return False
    return True


def commit_of(revision: str) -> str:
    """The commit in a revision as codegraph writes it (``weekly-2026.12.02-17-gcbe00e709f``:
    a ``git describe``), or the revision itself."""
    m = re.search(r"-g([0-9a-f]{7,40})$", revision)
    return m.group(1) if m else revision


def same_revision(a: str, b: str) -> bool:
    """Whether two revisions name the same commit (either may be an abbreviation)."""
    x, y = commit_of(a), commit_of(b)
    if not x or not y:
        return False
    return x.startswith(y) or y.startswith(x)


def snippet_sha(lines: list[str], start: int, end: int) -> str:
    """The anchor's hash of lines ``start``..``end`` (1-based), as codegraph's hand check."""
    return hashlib.sha256("\n".join(lines[start - 1 : end]).encode()).hexdigest()[:16]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    out = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        if line.strip():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out


class Results:
    """One results collection with its reviews."""

    def __init__(self, run_dir: str | Path, reviews_dir: str | Path | None = None) -> None:
        self.run_dir = Path(run_dir)
        path = self.run_dir / RECORDS
        if not path.is_file():
            raise ResultsError(f"{self.run_dir}: no {RECORDS} (not a results collection)")
        self.records: dict[str, Result] = {}
        job = ""
        for rec in _read_jsonl(path):
            uid = rec.get("uid")
            if not isinstance(uid, str):
                continue
            prov = rec.get("provenance") or {}
            job = job or str(prov.get("job") or "")
            answer = rec.get("answer")
            self.records[uid] = Result(
                uid=uid,
                symbol=str(rec.get("qname") or rec.get("symbol") or uid),
                job=str(prov.get("job") or ""),
                revision=str(prov.get("revision") or ""),
                answer=answer if isinstance(answer, dict) else {},
                file=str(rec.get("file") or ""),
                line=int(rec.get("line") or 0),
                end=int(rec.get("end") or 0),
                provenance=prov,
                problems=tuple(map(str, rec.get("problems") or ())),
            )
        self.job = job or self.run_dir.name
        self.project = next(
            (
                str(r.provenance["project"])
                for r in self.records.values()
                if r.provenance.get("project")
            ),
            "",
        )
        self.reviews_dir = Path(reviews_dir).expanduser() if reviews_dir else None
        self.reviews: dict[str, Review] = {}
        self.extra: dict[str, Any] = {}  # in every verdict written (a host's tag)
        self.reload_reviews()

    @property
    def name(self) -> str:
        return self.run_dir.name

    def review_files(self) -> list[Path]:
        """Where verdicts are read from, in order (a later one wins a tie on time)."""
        files = [self.run_dir / SCORED]
        for base in (self.run_dir / REVIEWS, self.reviews_dir):
            if base is not None and (base / self.job).is_dir():
                files += sorted((base / self.job).glob("*.jsonl"))
        return files

    def write_dir(self) -> Path:
        """Where new verdicts go: the source's reviews folder, else the run's own."""
        return (self.reviews_dir or self.run_dir / REVIEWS) / self.job

    def reload_reviews(self) -> None:
        latest: dict[str, Review] = {}
        for path in self.review_files():
            for rec in _read_jsonl(path):
                uid, verdict = rec.get("uid"), rec.get("verdict")
                if uid not in self.records or verdict not in VERDICTS:
                    continue
                r = Review(
                    uid=uid,
                    verdict=verdict,
                    corrected=rec.get("corrected") or {},
                    reviewer=str(rec.get("reviewer") or ""),
                    note=str(rec.get("note") or ""),
                    at=str(rec.get("at") or ""),
                )
                if uid not in latest or r.at >= latest[uid].at:
                    latest[uid] = r
        self.reviews = latest

    # ---- reading -------------------------------------------------------------------------
    def state(self, uid: str) -> str:
        r = self.reviews.get(uid)
        return r.verdict if r else "unreviewed"

    def fields(self, uid: str) -> dict[str, Any]:
        """The answer as the person last left it: corrected fields replace the model's."""
        rec = self.records[uid]
        out = dict(rec.answer)
        r = self.reviews.get(uid)
        if r is not None and r.verdict == "corrected":
            out.update(r.corrected)
        return out

    def select(
        self, where: Mapping[str, Any] | None = None, review: str | None = None
    ) -> list[str]:
        """The uids whose fields meet ``where`` and whose review state passes ``review``:
        ``accepted`` (accepted or corrected), ``not-rejected``, or ``any``. Left out: accepted
        once any verdict exists, else any (D26)."""
        review = review or ("accepted" if self.reviews else "any")
        if review not in REVIEW_FILTERS:
            raise ResultsError(f"review is one of {', '.join(REVIEW_FILTERS)}, not {review!r}")
        out = []
        for uid, rec in self.records.items():
            if not rec.answer:
                continue
            state = self.state(uid)
            if review == "accepted" and state not in ("accepted", "corrected"):
                continue
            if review == "not-rejected" and state == "rejected":
                continue
            if matches(where, self.fields(uid)):
                out.append(uid)
        return out

    def overlay(self, uid: str, revision: str | None = None) -> dict[str, Any]:
        """The node's overlay values, namespaced by job (``dag-mutation.directness``): its
        fields, review state and whether it was judged at another revision than ``revision``
        (the graph's), when that is known."""
        rec = self.records[uid]
        out = {f"{self.job}.{k}": v for k, v in self.fields(uid).items()}
        out[f"{self.job}.review"] = self.state(uid)
        if revision:
            out[f"{self.job}.stale"] = not same_revision(rec.revision, revision)
        return out

    def counts(self) -> dict[str, int]:
        """How many records are in each review state (answered records only)."""
        out = dict.fromkeys(STATES, 0)
        for uid, rec in self.records.items():
            if rec.answer:
                out[self.state(uid)] += 1
        return out

    def precision(self) -> dict[str, Any]:
        """Of the reviewed records: how many, and the share accepted (strict) and accepted or
        corrected (lenient)."""
        c = self.counts()
        n = c["accepted"] + c["rejected"] + c["corrected"]
        return {
            "reviewed": n,
            "strict": round(c["accepted"] / n, 3) if n else None,
            "lenient": round((c["accepted"] + c["corrected"]) / n, 3) if n else None,
        }

    # ---- reviewing -----------------------------------------------------------------------
    def review(
        self,
        uid: str,
        verdict: str,
        corrected: Mapping[str, Any] | None = None,
        note: str = "",
        reviewer: str = "",
        source_lines: SourceLines | None = None,
        at: str | None = None,
        steps: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record a person's verdict on one record (a new line in the reviews folder; nothing
        else changes). ``steps``: the order it was judged in and which steps were seen
        (``review.steps.Walk.record``, D50); lines without them are from before that, and
        whoever does not know them passes them over. Returns the review record."""
        if uid not in self.records:
            raise ResultsError(f"{uid!r} is not in {self.name}")
        if verdict not in VERDICTS:
            raise ResultsError(f"verdict is one of {', '.join(VERDICTS)}, not {verdict!r}")
        corrected = dict(corrected or {})
        if bool(corrected) != (verdict == "corrected"):
            raise ResultsError("give corrected fields for, and only for, verdict corrected")
        if unknown := sorted(set(corrected) - set(self.records[uid].answer) - set(FIELD_KEYS)):
            raise ResultsError(f"corrected names fields the answer does not have: {unknown}")
        rec = self.records[uid]
        anchor: dict[str, Any] = {"file": rec.file, "line": rec.line, "end": rec.end}
        if source_lines is not None and rec.file and rec.line:
            lines = source_lines(rec.file, rec.revision)
            if lines:
                anchor["snippet_sha"] = snippet_sha(lines, rec.line, rec.end or rec.line)
        p = rec.provenance
        when = at or datetime.now(UTC).isoformat(timespec="seconds")
        out = {
            "uid": uid,
            "symbol": rec.symbol,
            "anchor": anchor,
            "job": rec.job or self.job,
            "prompt": p.get("prompt", ""),
            "prompt_sha": p.get("prompt_sha", ""),
            "pack_sha": p.get("pack_sha", ""),
            "revision": rec.revision,
            "verdict": verdict,
            "corrected": corrected,
            "reviewer": reviewer,
            "note": note,
            "at": when,
            **(steps or {}),
        } | self.extra
        folder = self.write_dir()
        folder.mkdir(parents=True, exist_ok=True)
        who = re.sub(r"[^a-z0-9]+", "-", reviewer.lower()).strip("-") or "reviewer"
        path = folder / f"{when[:10]}-{who}.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
        self.reload_reviews()
        return out


def git_source_lines(checkouts: Mapping[str, Path], project: str = "") -> SourceLines | None:
    """Source lines at a revision from the project's checkout (``git show``), for anchors; None
    when there is no checkout for it."""
    import subprocess

    checkout = checkouts.get(project) or checkouts.get("*")
    if checkout is None:
        return None

    def lines(file: str, revision: str) -> list[str] | None:
        if revision.startswith("-"):  # git would take it for an option
            return None
        out = subprocess.run(
            ["git", "-C", str(checkout), "show", f"{commit_of(revision)}:{file}"],
            capture_output=True,
            text=True,
            check=False,
        )
        return out.stdout.splitlines() if out.returncode == 0 else None

    return lines


def find_run(run: str, folders: Iterable[str | Path] = ()) -> Path:
    """A results collection by path, or by name in one of ``folders`` (a source's results
    folders, each holding run directories). ResultsError lists what there is."""
    path = Path(run).expanduser()
    if path.is_absolute():
        if (path / RECORDS).is_file():
            return path
        raise ResultsError(f"{path}: no {RECORDS}")
    seen: list[str] = []
    for folder in folders:
        base = Path(folder).expanduser()
        if (base / run / RECORDS).is_file():
            return base / run
        if base.is_dir():
            seen += sorted(p.name for p in base.iterdir() if (p / RECORDS).is_file())
    if not seen:
        raise ResultsError(f"no results collection {run!r}: the source names no results folder")
    raise ResultsError(f"no results collection {run!r}; there are: {', '.join(seen)}")


def runs_in(folders: Iterable[str | Path]) -> list[Path]:
    """Every results collection in ``folders``, newest name last."""
    out: list[Path] = []
    for folder in folders:
        base = Path(folder).expanduser()
        if base.is_dir():
            out += sorted(p for p in base.iterdir() if (p / RECORDS).is_file())
    return out
