"""What the person has selected in the editor (no Qt): the extension reports it with the host
method ``editor.focus``, and a model asks for it with the ``editor_focus`` tool. So the person
says "look at the selected material" and Claude finds out which one; nothing is pushed into a
conversation.

With a presenter (qt-graphkit-app, proposal B5) it also keeps what is selected in the graph
(``graph``) and the last few events of note (``recent``): prompt context, read on request.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from typing import Any

from graphkit_core.tools import ToolSpec
from graphkit_core.versioned import now

KEYS = ("work_item", "material", "target", "file", "kind", "title", "path", "node", "job")
GRAPH_IDS = 20  # node ids kept of a graph selection
RECENT = 10


class EditorFocus:
    def __init__(self) -> None:
        self.focus: dict[str, Any] = {}
        self.graph: dict[str, Any] = {}
        self.recent: deque[dict[str, Any]] = deque(maxlen=RECENT)

    def graph_selection(self, ids: list[str], source: str = "") -> None:
        """What the person selected in the graph (``events.selection``); kept as one event of
        note, replacing the last one if that was a selection too (bursts keep the latest)."""
        ids = [str(i) for i in ids]
        self.graph = {"ids": ids[:GRAPH_IDS], "count": len(ids), "at": now()}
        if source:
            self.graph["source"] = source
        self.note("graph selection", f"{len(ids)} node(s)" + (f": {ids[0]}" if ids else ""))

    def note(self, kind: str, text: str) -> None:
        """An event of note, for ``recent_events``; a repeat of the same kind replaces it."""
        if self.recent and self.recent[-1]["kind"] == kind:
            self.recent.pop()
        self.recent.append({"kind": kind, "what": text, "at": now()})

    def set(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """The ``editor.focus`` host method: keep what the editor says is selected."""
        self.focus = {k: str(params[k]) for k in KEYS if params.get(k)}
        self.focus["at"] = now()
        return {"ok": True}

    def get(self) -> dict[str, Any]:
        if not self.focus:
            out: dict[str, Any] = {
                "selected": None,
                "note": "No editor has reported a selection yet.",
            }
        else:
            out = {
                "selected": dict(self.focus),
                "note": "What the person has selected in the Work Items or Job Builder view of "
                "their editor. Read the work item or material with read_work_item or "
                "read_material; the job with read_job_draft.",
            }
        if self.graph:
            out["graph_selection"] = dict(self.graph)
        if self.recent:
            out["recent_events"] = list(self.recent)
        return out

    def spec(self) -> ToolSpec:
        return ToolSpec(
            "editor_focus",
            "What the person has selected in their editor's Work Items or Job Builder view: a "
            "work item, a material, a charter or iteration file, a node of the job, and the "
            "target work item for new materials; with qt-graphkit-app open, also what is "
            "selected in the graph and the recent events of note. Use it when they say "
            '"this", "the selected material", "these nodes" and the like.',
            lambda: self.get(),
            {"type": "object", "properties": {}, "additionalProperties": False},
            group="editor",
        )
