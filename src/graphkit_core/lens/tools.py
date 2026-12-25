"""The lens tools (no Qt): list, read and save lenses; read and review results (D26).

A host gives where lenses are kept and how a run is found (its source's results folders and
reviews folder); the tools are the same for the app's chats, the core and Claude Code. Reviewing
records a person's verdict: the person approves each call, so a model may propose a verdict but
never records one alone.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from graphkit_core.lens.format import LensStore, loads, members, slug
from graphkit_core.lens.results import VERDICTS, Results, SourceLines
from graphkit_core.tools import ToolSpec, Words, detail, grouped, named

PAGE = 50
_RUN = {
    "type": "string",
    "description": "A results collection: a run's name (list_lenses lists them) or its path.",
}


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


def lens_tools(
    store: Callable[[], LensStore],
    results_for: Callable[[str], Results],
    runs: Callable[[], Iterable[Path]] = lambda: (),
    run_query: Callable[[str, Mapping[str, Any]], Iterable[str]] | None = None,
    author: Callable[[], str] = lambda: "",
    source_lines: Callable[[Results], SourceLines | None] = lambda res: None,
) -> list[ToolSpec]:
    def list_lenses() -> dict[str, Any]:
        return {
            "lenses": store().entries(),
            "results": [p.name for p in runs()],
            "folder": str(store().root),
        }

    def read_lens(name: str, offset: int = 0, limit: int = PAGE) -> dict[str, Any]:
        lens = store().load(name)
        m = members(lens, results_for, run_query)
        page = m.uids[offset : offset + limit]
        out: dict[str, Any] = {**lens.describe(), "members": len(m.uids), "offset": offset}
        if m.grouping is not None:
            out["about"] = m.about()
        if m.results is None:
            out["page"] = list(page)
            return out
        res = m.results
        out["review_filter"] = m.review
        out["counts"] = res.counts()
        out["precision"] = res.precision()
        out["page"] = [
            {
                "uid": u,
                "symbol": res.records[u].symbol,
                "review": res.state(u),
                "summary": res.fields(u).get("summary", ""),
            }
            for u in page
        ]
        return out

    def read_result(run: str, uid: str) -> dict[str, Any]:
        res = results_for(run)
        if uid not in res.records:
            raise KeyError(f"{uid!r} is not in {res.name}")
        rec = res.records[uid]
        r = res.reviews.get(uid)
        return {
            "uid": uid,
            "symbol": rec.symbol,
            "where": f"{rec.file}:{rec.line}-{rec.end}" if rec.file else "",
            "revision": rec.revision,
            "answer": dict(rec.answer),
            "fields": res.fields(uid),
            "review": res.state(uid),
            **(
                {
                    "verdict": {
                        "by": r.reviewer,
                        "at": r.at,
                        "note": r.note,
                        "corrected": r.corrected,
                    }
                }
                if r
                else {}
            ),
            **({"problems": list(rec.problems)} if rec.problems else {}),
        }

    def save_lens(toml: str, overwrite: bool = False) -> dict[str, Any]:
        path = store().save(toml, overwrite=overwrite)
        return {"saved": str(path), "lens": store().load(path.stem).describe()}

    def review_result(
        run: str,
        uid: str,
        verdict: str,
        corrected: dict[str, Any] | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        res = results_for(run)
        rec = res.review(uid, verdict, corrected, note, author(), source_lines(res))
        return {
            "recorded": {k: rec[k] for k in ("uid", "symbol", "verdict", "corrected", "reviewer")},
            "file": str(res.write_dir()),
            "counts": res.counts(),
            "precision": res.precision(),
        }

    def _save_lens_words(a: Mapping[str, Any]) -> Words:
        lens = loads(a["toml"])
        what = "Replace" if a.get("overwrite") and slug(lens.name) in store().files() else "Save"
        return Words(
            f"{what} the lens {named(lens.name)}?",
            f"{what} the lens",
            details=detail(description=lens.description),
        )

    def _review_result_words(a: Mapping[str, Any]) -> Words:
        res = results_for(a["run"])
        what = named(res.records[a["uid"]].symbol or a["uid"])
        asked = {
            "accepted": (f"Accept the answer about {what}?", "Accept it"),
            "rejected": (f"Reject the answer about {what}?", "Reject it"),
            "corrected": (f"Correct the answer about {what}?", "Correct it"),
        }[a["verdict"]]
        better = [f"{k} = {v}" for k, v in (a.get("corrected") or {}).items()]
        return Words(*asked, details=detail(should_be=better, note=a.get("note"), of=res.name))

    specs = [
        ToolSpec(
            "list_lenses",
            "The saved lenses (named selections of nodes: from a model job's results with "
            "conditions on its answers, or from a named query) and the results collections "
            "that can back one.",
            list_lenses,
            effect="read",
        ),
        ToolSpec(
            "read_lens",
            "A lens's members, a page at a time: for a results lens each member's symbol, "
            "review state (unreviewed, accepted, rejected, corrected) and summary, with the "
            "counts per state and the precision of what was reviewed.",
            read_lens,
            _obj(
                {
                    "name": {"type": "string"},
                    "offset": {"type": "integer", "minimum": 0},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 200},
                },
                ["name"],
            ),
            effect="read",
        ),
        ToolSpec(
            "read_result",
            "One node's record in a results collection: where it is, the model's answer, the "
            "fields as reviewed (corrections applied) and the latest verdict.",
            read_result,
            _obj({"run": _RUN, "uid": {"type": "string"}}, ["run", "uid"]),
            effect="read",
        ),
        ToolSpec(
            "save_lens",
            "Save a lens file (TOML): name, description, tags, and [results] (run, where: "
            "conditions on answer fields as in perspectives, review: accepted | not-rejected | "
            "any) or [query] (name, args). Returns the lens, or what is wrong. The user "
            "approves it.",
            save_lens,
            _obj({"toml": {"type": "string"}, "overwrite": {"type": "boolean"}}, ["toml"]),
            needs_approval=True,
            words=_save_lens_words,
            effect="write",
        ),
        ToolSpec(
            "review_result",
            "Record the person's verdict on one record of a results collection: accepted, "
            "rejected, or corrected (with the fields that should have been different), and a "
            "note. Propose it with what you found; the person approves or refuses each one. "
            "The run's records never change; the verdict is a review record beside them.",
            review_result,
            _obj(
                {
                    "run": _RUN,
                    "uid": {"type": "string"},
                    "verdict": {"type": "string", "enum": list(VERDICTS)},
                    "corrected": {"type": "object"},
                    "note": {"type": "string"},
                },
                ["run", "uid", "verdict"],
            ),
            needs_approval=True,
            words=_review_result_words,
            effect="write",
        ),
    ]
    return grouped("lenses", specs)
