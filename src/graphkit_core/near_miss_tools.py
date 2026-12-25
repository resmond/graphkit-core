"""The exception hook's tools (D65): ``near_misses`` and ``review_near_miss``, one interface for
the app and for agents over the editor link alike. The host hands in its ``ExceptionHook``."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from graphkit_core.perspective.exception_hook import REVIEWS, ExceptionHook
from graphkit_core.tools import ToolSpec, Words, detail, grouped, named


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required or [],
        "additionalProperties": False,
    }


def near_miss_tools(hook: Callable[[], ExceptionHook], by: Callable[[], str]) -> list[ToolSpec]:
    """``hook()``: the store; ``by()``: who is reviewing (the person or the model)."""

    def near_misses(waiting: bool = True) -> dict[str, Any]:
        entries = hook().entries(waiting=waiting)
        return {"near_misses": entries, "count": len(entries)}

    def review_near_miss(rule: str, node: str, review: str, note: str = "") -> dict[str, Any]:
        return {"reviewed": hook().review(rule, node, review, note, by())}

    def _review_near_miss_words(a: Any) -> Words:
        verdict = {
            "keep-out": "Keep {} out of the rule {}?",
            "widen-rule": "Say that the rule {1} should take {0}?",
            "note": "Add a note about {} and the rule {}?",
        }[a["review"]]
        yes = {"keep-out": "Keep it out", "widen-rule": "Say so", "note": "Add the note"}
        return Words(
            verdict.format(named(a["node"]), named(a["rule"])),
            yes[a["review"]],
            details=detail(note=a.get("note")),
        )

    return grouped(
        "presentation",
        [
            ToolSpec(
                "near_misses",
                "Near misses of the view's composite rules: nodes a rule's pattern matched and "
                "its gathering left out, each with the rule, the node and why (the exception "
                "hook). waiting (default true): only those not yet settled.",
                near_misses,
                _obj({"waiting": {"type": "boolean"}}),
            ),
            ToolSpec(
                "review_near_miss",
                "Review one near miss: keep-out (right as it is), widen-rule (the rule should "
                "take it; the rule itself is changed separately), or note (a remark; it stays "
                "waiting). The user approves it.",
                review_near_miss,
                _obj(
                    {
                        "rule": {"type": "string"},
                        "node": {"type": "string"},
                        "review": {"type": "string", "enum": list(REVIEWS)},
                        "note": {"type": "string"},
                    },
                    ["rule", "node", "review"],
                ),
                needs_approval=True,
                words=_review_near_miss_words,
                effect="write",
            ),
        ],
    )
