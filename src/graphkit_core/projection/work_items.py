"""The Work Items panel: work items, then each one's charter, its iterations and its materials
sorted into folders by category (until B3 this was drawn by the VS Code extension itself).

Node ids, stable across refreshes::

    item:<id>                      a work item
    charter:<id>                   its charter (opens the latest version)
    iterations:<id>                its iterations, newest first
    iteration:<id>:<ref>           one iteration
    materials:<id>                 its materials (lazy: read when expanded)
    category:<id>:<key>            materials of one category (CATEGORIES)
    material:<id>:<material id>    one material

Actions: ``set-target`` and ``open-in-builder`` on a work item, ``open-provenance`` on a
material. An action's result may ask the host to show another panel (``{"show": "builder"}``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from graphkit_core.projection.session import SessionState
from graphkit_core.projection.tree import Action, Decoration, Node, escape, message
from graphkit_core.work_items.driving import Driving
from graphkit_core.work_items.materials import Material, Materials
from graphkit_core.work_items.store import WorkItem, WorkItemError, WorkItemStore

PANEL = "workItems"


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    icon: str


# The folders materials are sorted into, in the order shown.
CATEGORIES = (
    Category("tests", "Test cases", "beaker"),
    Category("issues", "Issues & PRs", "issues"),
    Category("sources", "Excerpts & pages", "book"),
    Category("notes", "Notes", "note"),
    Category("code", "Code", "code"),
    Category("logs", "Logs", "output"),
    Category("files", "Files", "file"),
)
_BY_KEY = {c.key: c for c in CATEGORIES}
_ISSUE = re.compile(r"/(issues|pull)/(\d+)")
_ISSUE_TYPES = ("excerpt", "web-page", "literature", "note", "feature-request")
_TYPE_CATEGORY = {
    "excerpt": "sources",
    "web-page": "sources",
    "literature": "sources",
    "note": "notes",
    "feature-request": "notes",
    "code": "code",
    "log": "logs",
}
_TITLE_PREFIX = re.compile(
    r"^(?:open\s+)?(?:issue|pr|pull request)?\s*#\d+\s*(?:\([^)]*\))?\s*(?:test case)?\s*:\s*",
    re.IGNORECASE,
)
SET_TARGET = Action("set-target", "Set as Target for New Materials")
OPEN_PROVENANCE = Action("open-provenance", "Open Provenance")
OPEN_IN_BUILDER = Action("open-in-builder", "Open in Job Builder")
PRIVATE = Decoration("🔴", "Private: kept out of git")


# ---- materials: how each is shown -----------------------------------------------------------
def _meta(m: Material, key: str) -> str:
    return str(m.meta.get(key) or "")


def _origin(m: Material) -> dict[str, str]:
    origin = m.meta.get("origin") or {}
    return {str(k): str(v) for k, v in origin.items()} if isinstance(origin, dict) else {}


def issue_number(m: Material) -> tuple[str, bool] | None:
    """The issue or pull request a material came from: ("#31390", is a pull request), or None."""
    hit = _ISSUE.search(_origin(m).get("url", ""))
    return (f"#{hit.group(2)}", hit.group(1) == "pull") if hit else None


def category(m: Material) -> str:
    kind = _meta(m, "type")
    if kind == "test-case":
        return "tests"
    if issue_number(m) and kind in _ISSUE_TYPES:
        return "issues"
    return _TYPE_CATEGORY.get(kind, "files")


def short_name(m: Material) -> str:
    """The label, or the title without "Issue #N:", "#N test case:" and the like."""
    label = _meta(m, "label").strip()
    if label:
        return label
    return _TITLE_PREFIX.sub("", m.title).strip() or m.title


def icon(m: Material) -> str:
    if m.native:
        return "file-binary"
    if _meta(m, "type") == "test-case":
        return "beaker"
    issue = issue_number(m)
    if issue and category(m) == "issues":
        return "git-pull-request" if issue[1] else "issues"
    return _BY_KEY[category(m)].icon


def tooltip(m: Material) -> str:
    parts = [
        f"**{escape(m.title)}**",
        f"{escape(_meta(m, 'type'))} · {'shared' if m.shared else 'private'}",
    ]
    if _meta(m, "summary"):
        parts.append(escape(_meta(m, "summary")))
    if _meta(m, "why"):
        parts.append(f"*Why:* {escape(_meta(m, 'why'))}")
    origin = " · ".join(f"{k}: {v}" for k, v in _origin(m).items())
    if origin:
        parts.append(f"*Origin:* {escape(origin)}")
    captured = str(m.versions[0].meta.get("captured", ""))
    parts.append(f"*Captured:* {escape(captured)} · {escape(m.content_path.name)}")
    return "\n\n".join(parts)


def _natural(text: str) -> list[Any]:
    """Sort "Test 2" before "Test 10"."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


# ---- the panel -------------------------------------------------------------------------------
class WorkItemsPanel:
    id = PANEL

    def __init__(
        self,
        store: Callable[[], WorkItemStore],
        materials: Callable[[], Materials],
        session: SessionState,
        open_job: Callable[[str], str] | None = None,
    ) -> None:
        self.store = store
        self.materials = materials
        self.session = session
        self.open_job = open_job  # opens a work item's job in the Job Builder

    # describe.tree
    def tree(self, node_id: str | None = None) -> list[Node]:
        """The top rows, or the children of a lazy node."""
        if node_id is None:
            return self._items()
        kind, item_id, rest = _split(node_id)
        if kind == "materials":
            return self._materials(item_id)
        if kind == "category":
            mats = [m for m in self.materials().list(item_id) if category(m) == rest]
            return [self._material(item_id, m) for m in sorted(mats, key=self._order)]
        raise KeyError(node_id)

    def _items(self) -> list[Node]:
        store = self.store()
        rows = [self._item(i) for i in store.items()]
        if not rows:
            rows.append(message("none", "No work items in this repository yet"))
        if store.problems:
            rows.append(
                Node(
                    "unreadable",
                    f"{len(store.problems)} unreadable file(s)",
                    icon="warning",
                    state="problem",
                    tooltip="\n\n".join(escape(str(p)) for p in store.problems),
                )
            )
        return rows

    def _item(self, item: WorkItem) -> Node:
        target = self.session.target == item.id
        offered = ([] if target else ["Set as Target for new materials"]) + (
            ["Open in Job Builder"] if self.open_job else []
        )
        hint = ("New materials go here. " if target else "") + (
            f"Actions: {', '.join(offered)}" if offered else ""
        )
        driver = Driving(self.store().root).current(item.id)
        driving = (
            Decoration(
                "●", escape(f"Driving: {driver.who}: {driver.intent} (until {driver.until})")
            )
            if driver is not None
            else None
        )
        revisions = len(item.charters)
        iterations = [
            Node(
                f"iteration:{item.id}:{v.ref}",
                v.ref,
                description="latest" if v is item.iteration else "",
                icon="markdown",
                tooltip=escape(str(v.path)),
                open=str(v.path),
            )
            for v in reversed(item.iterations)  # newest first
        ] or [message(f"iterations:{item.id}:none", "No iterations yet")]
        return Node(
            f"item:{item.id}",
            item.title,
            description=item.status
            + (" · target" if target else "")
            + (f" · driving: {driver.who}" if driver is not None else ""),
            decoration=driving,
            icon="target" if target else "checklist",
            tooltip=escape(
                f"{item.id}\n{len(item.iterations)} iteration(s), updated {item.updated}"
            )
            + f"\n\n{hint}",
            actions=([] if target else [SET_TARGET]) + ([OPEN_IN_BUILDER] if self.open_job else []),
            children=[
                Node(
                    f"charter:{item.id}",
                    "Charter",
                    description=f"v{revisions}" if revisions > 1 else "",
                    icon="milestone",
                    tooltip=escape(
                        f"{item.charter.ref}: title, intent, background, related work\n"
                        f"{item.charter.path}"
                    ),
                    open=str(item.charter.path),
                ),
                Node(
                    f"iterations:{item.id}",
                    "Iterations",
                    description=str(len(item.iterations)),
                    icon="history",
                    children=iterations,
                ),
                Node(f"materials:{item.id}", "Materials", icon="library", lazy=True),
            ],
        )

    def _materials(self, item_id: str) -> list[Node]:
        mats = self.materials().list(item_id)
        if not mats:
            return [message(f"materials:{item_id}:none", "No materials yet")]
        rows = []
        for c in CATEGORIES:
            these = sorted((m for m in mats if category(m) == c.key), key=self._order)
            if not these:
                continue
            private = sum(1 for m in these if not m.shared)
            rows.append(
                Node(
                    f"category:{item_id}:{c.key}",
                    c.label,
                    description=f"{len(these)}" + (f" · {private} private" if private else ""),
                    icon=c.icon,
                    children=[self._material(item_id, m) for m in these],
                )
            )
        return rows

    @staticmethod
    def _order(m: Material) -> list[Any]:
        return _natural(short_name(m))

    @staticmethod
    def _material(item_id: str, m: Material) -> Node:
        issue = issue_number(m)
        return Node(
            f"material:{item_id}:{m.id}",
            short_name(m),
            description=issue[0] if issue else "",
            icon=icon(m),
            tooltip=tooltip(m),
            # a native file (FreeCAD document) opens as its provenance: an editor cannot show it
            open=str(m.latest.path if m.native else m.content_path),
            decoration=None if m.shared else PRIVATE,
            actions=[OPEN_PROVENANCE],
        )

    # events.select
    def focus(self, node_id: str) -> dict[str, str]:
        """What a selected row is, for the editor_focus tool."""
        kind, item_id, rest = _split(node_id)
        out: dict[str, str] = {"work_item": item_id}
        if kind == "item":
            out.update(kind="work item", title=self._find(item_id).title)
        elif kind == "charter":
            charter = self._find(item_id).charter
            out.update(kind="charter", file=charter.ref, path=str(charter.path))
        elif kind == "iteration":
            v = self.store().version(item_id, rest)
            out.update(kind="iteration", file=v.ref, path=str(v.path))
        elif kind == "material":
            m = self.materials().material(item_id, rest)
            out.update(
                material=m.id,
                kind=f"material ({_meta(m, 'type')})",
                title=m.title,
                path=str(m.content_path),
            )
        elif kind == "category":
            out["kind"] = f"materials: {rest}"
        elif kind in ("iterations", "materials"):
            out["kind"] = kind
        else:
            return {}
        if self.session.target:
            out["target"] = self.session.target
        return out

    # events.action
    def action(self, node_id: str, action: str) -> dict[str, Any]:
        """Do ``action`` on a row. The result tells the host what to do next: ``{"open": path}``
        to open a file, or nothing."""
        kind, item_id, rest = _split(node_id)
        if kind == "item" and action == SET_TARGET.id:
            self._find(item_id)  # it exists
            self.session.set_target(item_id)
            return {}
        if kind == "item" and action == OPEN_IN_BUILDER.id and self.open_job:
            self._find(item_id)
            return {"message": self.open_job(item_id), "show": "builder"}
        if kind == "material" and action == OPEN_PROVENANCE.id:
            m = self.materials().material(item_id, rest)
            return {"open": str(m.latest.path), "as": "text"}
        raise KeyError(f"{node_id}: no action {action!r}")

    def _find(self, item_id: str) -> WorkItem:
        try:
            return self.store().item(item_id)
        except WorkItemError as exc:
            raise KeyError(item_id) from exc


def _split(node_id: str) -> tuple[str, str, str]:
    kind, _, rest = node_id.partition(":")
    item_id, _, more = rest.partition(":")
    return kind, item_id, more
