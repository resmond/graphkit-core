"""The findings probe (open-source analysis base, first probe): findings and measures for one
function or file, as plain data, for the app's chat and for agents over the editor link alike.

The rows come from the source's text tables titled ``Findings`` and ``Measures`` (codegraph's
mapping has them, beside the source text in the text viewer), so what the person reads and what
a model is told are one query. A table's note is what it cannot see, and goes with the answer.

The host hands in its node text provider (``Texts`` or ``TableText``, anything with
``tables(node)``) and a way to find a shown node by id.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from graphkit_core.model import Node
from graphkit_core.node_text import TableSpec, TextUnavailable
from graphkit_core.tools import ToolSpec, grouped

FINDINGS, MEASURES = "Findings", "Measures"
SHOWN = 30  # findings listed in an answer; the rest are counted


class Tables(Protocol):
    def tables(self, node: Node) -> list[tuple[TableSpec, Sequence[Mapping[str, object]]]]: ...


def findings_report(text: Tables, node: Node, shown: int = SHOWN) -> dict[str, Any]:
    """Findings and measures for ``node``: the measures, counts by state, tool and rule, the
    first ``shown`` findings (new first), and the tables' notes as what is not seen."""
    found = {spec.title: (spec, rows) for spec, rows in text.tables(node)}
    if FINDINGS not in found and MEASURES not in found:
        return {
            "node": node.id,
            "none": f"the source has no findings or measures for a {node.type}",
        }
    measures = {str(r["Measure"]): r["Value"] for r in found.get(MEASURES, (None, ()))[1]}
    findings = [
        {
            "state": r.get("section") or "",
            "line": r.get("Line"),
            "tool": r.get("Tool"),
            "rule": r.get("Rule"),
            "level": r.get("Level"),
            "seen": r.get("Seen"),
            "message": r.get("Message"),
        }
        for r in found.get(FINDINGS, (None, ()))[1]
    ]
    shown = max(shown, 0)
    out: dict[str, Any] = {
        "node": node.id,
        "label": node.label,
        "type": node.type,
        "measures": measures,
        "findings_total": len(findings),
        "by_state": dict(Counter(f["state"] for f in findings)),
        "by_tool": dict(Counter(f["tool"] for f in findings)),
        "top_rules": dict(Counter(f["rule"] for f in findings).most_common(5)),
        "findings": findings[:shown],
        "not_shown": max(len(findings) - shown, 0),
        "not_seen": [spec.note for spec, _ in found.values() if spec.note],
    }
    return out


def findings_text(report: Mapping[str, Any]) -> str:
    """A short text form of ``findings_report``."""
    if "none" in report:
        return f"{report['node']}: {report['none']}"
    out = [f"{report['label']} ({report['type']})"]
    out += [f"  {k}: {v}" for k, v in report["measures"].items()]
    states = ", ".join(f"{n} {s}" for s, n in report["by_state"].items())
    out.append(f"{report['findings_total']} findings" + (f" ({states})" if states else ""))
    out += [
        f"  {f['state']:9} {f['line']}: {f['rule']} ({f['tool']}) {f['message']}"
        for f in report["findings"]
    ]
    if report["not_shown"]:
        out.append(f"  ... {report['not_shown']} more")
    out += [f"Not seen: {n}" for n in report["not_seen"]]
    return "\n".join(out)


def findings_tools(
    text: Callable[[], Tables | None], node: Callable[[str], Node | None]
) -> list[ToolSpec]:
    """``text()``: the open source's node text provider; ``node(id)``: a shown node."""

    def findings_for(node_id: str, show: int = SHOWN) -> dict[str, Any]:
        provider, n = text(), node(node_id)
        if n is None:
            return {"node": node_id, "none": "not shown in the view"}
        if provider is None or not hasattr(provider, "tables"):
            return {"node": node_id, "none": "the open source has no tables of node text"}
        try:
            return findings_report(provider, n, show)
        except TextUnavailable as exc:
            return {"node": node_id, "none": f"not read: {exc}"}

    return grouped(
        "node-text",
        [
            ToolSpec(
                "findings_for",
                "Findings and measures for one function or file shown in the view: what the "
                "night run's analyzers found there (tool, rule, level, line, message; state new, "
                "unchanged or fixed, and when last seen), counts by state, tool and rule, the "
                "measures in the graph (lines, complexity, the file's commits and authors), and "
                "what the source cannot see. show: how many findings to list (default 30, new "
                "first); the rest are counted.",
                findings_for,
                {
                    "type": "object",
                    "properties": {
                        "node_id": {
                            "type": "string",
                            "description": "A node id as describe_view gives it.",
                        },
                        "show": {"type": "integer", "minimum": 0},
                    },
                    "required": ["node_id"],
                    "additionalProperties": False,
                },
            )
        ],
    )
