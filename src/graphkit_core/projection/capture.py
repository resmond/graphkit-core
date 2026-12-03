"""Keeping something as a material, and choosing the target work item: the forms and what their
submission writes (until B3 the VS Code extension asked these questions itself).

The host gathers the facts only it has (where the text came from) and draws the form the core
describes. On submit it sends the values, the form's context back, and the payload: the text or
the file's path, and its provenance (repository-relative path, lines, commit), which the core
records. The core writes the material through the same tool a model uses (``add_material`` or
``import_material``), so both go through one set of checks.

Facts, by ``source``:

- ``selection``: ``name`` (the file's name), ``lines`` ("12-40"), ``format`` (its extension)
- ``clipboard``: ``line_count``, ``first_line``
- ``file``: ``name``
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import PurePath
from typing import Any

from graphkit_core.projection.forms import Choice, Field, Form
from graphkit_core.work_items.materials import FORMATS, LABEL_MAX, TYPES
from graphkit_core.work_items.store import WorkItem

SOURCES = ("selection", "clipboard", "file")
CODE_FORMATS = frozenset(
    {"py", "c", "h", "cc", "cpp", "cxx", "hpp", "js", "ts", "sh", "cmake", "scad", "csg", "fcmacro"}
)
TEST_FORMATS = frozenset({"csg", "scad", "fcstd"})  # a whole file of these is usually a test case
CLIPBOARD_FORMATS = ("md", "txt", "log")
PAYLOAD_KEYS = ("text", "path", "origin_file", "lines", "commit", "origin_note")
_ISSUE_PREFIX = re.compile(r"^(?:issue|pr|pull request)?\s*#\d+\s*:\s*", re.IGNORECASE)


def suggest_label(text: str) -> str:
    """A label to start from: the text cut at a word, without a leading "Issue #N:"."""
    t = re.sub(r"\s+", " ", _ISSUE_PREFIX.sub("", text)).strip()
    if len(t) > LABEL_MAX:
        t = t[: LABEL_MAX - 1]
        cut = t.rfind(" ")
        t = (t[:cut] if cut > 15 else t) + "…"
    return t


def _guess(source: str, facts: Mapping[str, Any]) -> tuple[str, str, str, str]:
    """(form title, default title, default type, default format) for the facts."""
    name = str(facts.get("name") or "")
    if source == "selection":
        lines = str(facts.get("lines") or "")
        fmt = str(facts.get("format") or "").lower()
        fmt = fmt if fmt in FORMATS else "txt"
        where = f"{name}:{lines}" if lines else name
        return f"Keep {where}", where, "code" if fmt in CODE_FORMATS else "excerpt", fmt
    if source == "clipboard":
        count = int(facts.get("line_count") or 0)
        first = str(facts.get("first_line") or "").strip()[:60]
        return f"Keep the clipboard ({count} lines)", first, "excerpt", "md"
    ext = PurePath(name).suffix.lstrip(".").lower()
    kind = (
        "log"
        if ext == "log"
        else "test-case"
        if ext in TEST_FORMATS
        else "code"
        if ext in CODE_FORMATS
        else "file"
    )
    return f"Keep {name}", PurePath(name).stem, kind, ""


def target_field(items: list[WorkItem], target: str | None) -> Field:
    return Field(
        "work_item",
        "Which work item should new materials go to?",
        "choice",
        value=target or "",
        choices=[Choice(i.id, i.title, i.status, i.id) for i in items],
        required=True,
    )


def target_form(items: list[WorkItem], target: str | None) -> Form:
    if not items:
        raise ValueError("no work items yet: ask Claude to create one, or create one in the app")
    return Form("target", "Target work item", [target_field(items, target)], submit="Set")


def capture_form(facts: Mapping[str, Any], items: list[WorkItem], target: str | None) -> Form:
    """The form for keeping a selection, the clipboard or a file. It asks for the work item
    first only when no target is set (the choice becomes the target)."""
    source = str(facts.get("source") or "")
    if source not in SOURCES:
        raise ValueError(f"source is one of {', '.join(SOURCES)}: {source!r}")
    heading, title, kind, fmt = _guess(source, facts)
    fields: list[Field] = []
    if not target or target not in {i.id for i in items}:
        if not items:
            raise ValueError(
                "no work items yet: ask Claude to create one, or create one in the app"
            )
        fields.append(target_field(items, None))
    fields += [
        Field("title", "Title", value=title, required=True),
        Field(
            "label",
            f"Short label for the tree (at most {LABEL_MAX} characters; empty: the title)",
            value=suggest_label(title),
            max=LABEL_MAX,
        ),
        Field(
            "type",
            "Type of material",
            "choice",
            value=kind,
            choices=[Choice(t, t, "suggested" if t == kind else "") for t in TYPES],
            required=True,
        ),
    ]
    if source == "clipboard":
        fields += [
            Field(
                "format",
                "Format of the text",
                "choice",
                value=fmt,
                choices=[Choice(f, f) for f in CLIPBOARD_FORMATS],
                required=True,
            ),
            Field("url", "Where it came from (URL; optional)", placeholder="https://..."),
        ]
    fields += [
        Field("why", "Why keep it? (optional)"),
        Field("summary", "One-line summary (optional)"),
    ]
    context = {
        k: facts[k]
        for k in ("source", "name", "lines", "format", "line_count", "first_line")
        if k in facts
    }
    if fmt:
        context["format"] = fmt
    return Form("capture", heading, fields, context=context)


def capture_call(
    form: Form, values: Mapping[str, str], target: str, payload: Mapping[str, Any]
) -> tuple[str, dict[str, Any]]:
    """The tool and its arguments that keep the material (``values`` already checked)."""
    source = form.context["source"]
    args: dict[str, Any] = {
        "id": target,
        "title": values["title"],
        "label": values.get("label", ""),
        "type": values["type"],
        "summary": values.get("summary", ""),
        "why": values.get("why", ""),
    }
    origin = {k: str(payload[k]) for k in PAYLOAD_KEYS[2:] if payload.get(k)}
    if source == "file":
        if not payload.get("path"):
            raise ValueError("the file's path is missing")
        origin.pop("lines", None)  # a whole file
        return "import_material", {**args, "path": str(payload["path"]), **origin}
    text = str(payload.get("text") or "")
    if not text.strip():
        raise ValueError("there is no text to keep")
    fmt = values.get("format") or str(form.context.get("format") or "md")
    if source == "clipboard":
        origin = {}  # the clipboard has no file; its URL is a field
        if values.get("url"):
            args["url"] = values["url"]
    return "add_material", {**args, "text": text, "format": fmt, **origin}
