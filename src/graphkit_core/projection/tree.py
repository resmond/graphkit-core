"""A panel's tree as data (``describe.tree``): what a host needs to draw each row, nothing more.

Icons are codicon names (``checklist``, ``beaker``...): VS Code draws them as they are, and
another host maps them to its own. A tooltip is Markdown, with every piece of text from people
or the web escaped (``escape``): a host shows it as untrusted Markdown, so no link in it runs a
command.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

STATES = ("", "empty", "filled", "problem")


@dataclass
class Action:
    """Something the person can do to a node; ``events.action`` with its id does it."""

    id: str
    label: str
    confirm: str = ""  # a question to ask first, when the action cannot be undone


@dataclass
class Decoration:
    """A mark at the end of a row (VS Code's file decorations): a badge and why it is there."""

    badge: str
    tooltip: str


@dataclass
class Node:
    id: str  # unique in the panel, stable across refreshes: hosts keep expansion and selection
    label: str
    description: str = ""
    icon: str = ""
    tooltip: str = ""  # Markdown, untrusted text escaped
    state: str = ""  # STATES: empty, filled or problem (the builder's steps), or nothing
    open: str = ""  # the file a click opens, if any
    form: str = ""  # or the form a click asks for: describe.form {form, facts: {panel, node}}
    decoration: Decoration | None = None
    actions: list[Action] = field(default_factory=list)
    children: list[Node] | None = None  # None: a leaf, unless ``lazy``
    lazy: bool = False  # it has children, fetched with ``describe.tree {node}`` when expanded
    expanded: bool = False

    def __post_init__(self) -> None:
        if self.state not in STATES:
            raise ValueError(f"a node's state is one of {STATES}: {self.state!r}")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "label": self.label}
        for key in ("description", "icon", "tooltip", "state", "open", "form"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.decoration is not None:
            out["decoration"] = {
                "badge": self.decoration.badge,
                "tooltip": self.decoration.tooltip,
            }
        if self.actions:
            out["actions"] = [
                {"id": a.id, "label": a.label, **({"confirm": a.confirm} if a.confirm else {})}
                for a in self.actions
            ]
        if self.children is not None:
            out["children"] = [c.to_dict() for c in self.children]
        if self.lazy:
            out["lazy"] = True
        if self.expanded:
            out["expanded"] = True
        return out


def message(node_id: str, text: str, icon: str = "info", state: str = "") -> Node:
    """A row that only says something ("No materials yet")."""
    return Node(node_id, text, icon=icon, state=state)


_MARKDOWN = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>])")


def escape(text: str) -> str:
    """Text shown literally in a Markdown tooltip."""
    return _MARKDOWN.sub(r"\\\1", str(text))
