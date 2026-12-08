"""The comparison of a variants run (no Qt): one table per measure, variants against inputs.

Each cell sums up the repeats of one variant on one input: ``ok`` as ``3/3``, a number by the
matrix's summary (best or median). A cell with a failed repeat says so, with the last line of
the output; an input where the variants give different values for a measure other than time is
marked, because that is often the point (a fix that changes a result, or one that hides it).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from graphkit_core.variants.matrix import row, summarise

TIME = "seconds"
REL_TOL = 1e-6


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x):
        return None
    return float(x)


def _fmt(x: float | None) -> str:
    if x is None:
        return "-"
    if x == 0 or 1e-3 <= abs(x) < 1e6:
        return f"{x:.4g}" if abs(x) < 1 else f"{x:,.2f}".rstrip("0").rstrip(".")
    return f"{x:.3e}"


def _last_error(rec: Mapping[str, Any]) -> str:
    if rec.get("timed_out"):
        return "timed out"
    for line in reversed(rec.get("tail") or []):
        line = str(line).strip()
        if line and not line.startswith("MEASURE "):
            return line[:120]
    return f"exit {rec.get('exit')}"


def compare(
    records: Iterable[Mapping[str, Any]],
    variants: list[str],
    inputs: list[str],
    measures: list[str],
    how: str = "best",
    timing: Iterable[str] = (),
) -> dict[str, Any]:
    """The tables: {measure: {input: {variant: cell}}}, plus failures and differences.
    ``inputs`` are the matrix's rows: with axes, an input with its setting (``matrix.row``).

    Only successful repeats count towards a measure's value; time is taken from successful
    repeats too, so a fast failure does not look like a fast fix. ``timing``: measures that are
    times, which are not marked when the variants differ (like ``seconds``).
    """
    times = set(timing)
    cells: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for rec in records:
        key = (str(rec["variant"]), row(str(rec["input"]), rec.get("axes")))
        cells.setdefault(key, []).append(rec)
    tables: dict[str, dict[str, dict[str, str]]] = {"ok": {}}
    values: dict[str, dict[str, dict[str, float | None]]] = {}
    failures: list[dict[str, str]] = []
    for measure in [TIME, *measures]:
        tables[measure] = {}
        values[measure] = {}
    for item in inputs:
        tables["ok"][item] = {}
        for measure in [TIME, *measures]:
            tables[measure][item] = {}
            values[measure][item] = {}
        for v in variants:
            recs = cells.get((v, item), [])
            good = [r for r in recs if r.get("ok")]
            bad = [r for r in recs if not r.get("ok")]
            tables["ok"][item][v] = f"{len(good)}/{len(recs)}" if recs else "-"
            if bad:
                failures.append({"variant": v, "input": item, "error": _last_error(bad[-1])})
            for measure in [TIME, *measures]:
                if measure == TIME:
                    nums = [x for r in good if (x := _num(r.get("seconds"))) is not None]
                else:
                    nums = [
                        x
                        for r in good
                        if (x := _num((r.get("measures") or {}).get(measure))) is not None
                    ]
                value = summarise(nums, how)
                values[measure][item][v] = value
                text = _fmt(value)
                if bad and not good:
                    text = "FAILED"
                elif bad:
                    text += f" ({len(bad)} failed)"
                tables[measure][item][v] = text
    differs: dict[str, list[str]] = {}
    for measure in measures:
        if measure in times:
            continue
        for item in inputs:
            got = [x for x in values[measure][item].values() if x is not None]
            if len(got) > 1 and any(
                not math.isclose(x, got[0], rel_tol=REL_TOL, abs_tol=1e-9) for x in got
            ):
                differs.setdefault(measure, []).append(item)
    oks = {item: {v: tables["ok"][item][v] for v in variants} for item in inputs}
    differs["ok"] = [item for item in inputs if len(set(oks[item].values()) - {"-"}) > 1]
    return {
        "summary": how,
        "tables": tables,
        "failures": failures,
        "differs": {k: v for k, v in differs.items() if v},
    }


def markdown(
    comparison: Mapping[str, Any],
    variants: list[str],
    inputs: list[str],
    meta: Mapping[str, Any],
) -> str:
    """The comparison as Markdown, for a person and for a material."""
    short = _short_names(inputs)
    lines = [f"# {meta.get('title') or meta.get('matrix')}", ""]
    lines += [
        f"- Matrix: `{meta.get('matrix')}`, run `{meta.get('run')}`, started {meta.get('started')}",
        f"- Repository: `{meta.get('repository')}`",
    ]
    for v in meta.get("variants") or []:
        lines.append(
            f"- Variant `{v['name']}`: {v['commit'][:10]} ({v['root']})"
            + (f" - {v['note']}" if v.get("note") else "")
        )
    if b := meta.get("build"):
        lines.append(
            f"- Build: `{b.get('path')}` at {(b.get('commit') or 'an unknown revision')[:10]}"
        )
    m = meta.get("machine") or {}
    if m:
        lines.append(f"- Machine: {m.get('cpu')}, {m.get('cores')} cores, {m.get('system')}")
    if fin := meta.get("finished"):
        lines.append(
            f"- Ended: {fin.get('state')}, {fin.get('runs')} runs, {fin.get('failed')} failed"
        )
    for note in meta.get("notes") or []:
        lines.append(f"- **Note:** {note}")
    lines += ["", f"Each cell: the {comparison['summary']} of the successful repeats.", ""]
    differs = comparison.get("differs", {})
    for measure, table in comparison["tables"].items():
        title = "runs that succeeded" if measure == "ok" else measure
        lines += [f"## {title}", ""]
        lines.append("| input | " + " | ".join(variants) + " |")
        lines.append("|---|" + "---|" * len(variants))
        for item in inputs:
            mark = " **(differs)**" if item in differs.get(measure, []) else ""
            row = [table[item].get(v, "-") for v in variants]
            lines.append(f"| `{short[item]}`{mark} | " + " | ".join(row) + " |")
        lines.append("")
    if comparison["failures"]:
        lines += ["## Failures (the last line of each failed run's output)", ""]
        for f in comparison["failures"]:
            lines.append(f"- `{f['variant']}` on `{short[f['input']]}`: {f['error']}")
        lines.append("")
    return "\n".join(lines)


def _short_names(inputs: list[str]) -> dict[str, str]:
    """Each input by its file name, or with its parent folder when names repeat."""
    names = [Path(i).name for i in inputs]
    out = {}
    for i, n in zip(inputs, names, strict=True):
        out[i] = f"{Path(i).parent.name}/{n}" if names.count(n) > 1 else n
    return out
