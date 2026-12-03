"""What the person has selected in the editor (no Qt): the extension reports it with the host
method ``editor.focus``, and a model asks for it with the ``editor_focus`` tool. So the person
says "look at the selected material" and Claude finds out which one; nothing is pushed into a
conversation.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from graphkit_core.tools import ToolSpec
from graphkit_core.versioned import now

KEYS = ("work_item", "material", "target", "file", "kind", "title", "path")


class EditorFocus:
    def __init__(self) -> None:
        self.focus: dict[str, Any] = {}

    def set(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """The ``editor.focus`` host method: keep what the editor says is selected."""
        self.focus = {k: str(params[k]) for k in KEYS if params.get(k)}
        self.focus["at"] = now()
        return {"ok": True}

    def get(self) -> dict[str, Any]:
        if not self.focus:
            return {"selected": None, "note": "No editor has reported a selection yet."}
        return {
            "selected": dict(self.focus),
            "note": "What the person has selected in the Work Items view of their editor. "
            "Read the work item or material with read_work_item or read_material.",
        }

    def spec(self) -> ToolSpec:
        return ToolSpec(
            "editor_focus",
            "What the person has selected in their editor's Work Items view: a work item, a "
            "material, a charter or iteration file, and the target work item for new "
            'materials. Use it when they say "this", "the selected material" and the like.',
            lambda: self.get(),
            {"type": "object", "properties": {}, "additionalProperties": False},
            group="editor",
        )
