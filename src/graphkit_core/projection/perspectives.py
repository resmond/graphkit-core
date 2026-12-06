"""The Perspectives panel (D25 step 5): the perspective the graph shows now, and the saved ones.

Node ids::

    shown              what qt-graphkit-app reported showing (``events.perspective``)
    saved:<file>       a saved perspective (its file name without .toml)

A click on a saved perspective opens its file. Its action ``show`` asks the app to show it:
``present.perspective`` carries the perspective's file form, so a renderer needs no access to
the store.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from graphkit_core.perspective import PerspectiveError, PerspectiveStore, to_dict
from graphkit_core.projection.tree import Action, Node, escape, message

PANEL = "perspectives"
SHOW = Action("show", "Show in Graph")


def _camera_text(camera: Any) -> str:
    if not isinstance(camera, Mapping):
        return ""
    if "viewpoint" in camera:
        return str(camera["viewpoint"])
    return f"yaw {camera.get('yaw', 0)}°, pitch {camera.get('pitch', 0)}°"


class PerspectivesPanel:
    id = PANEL

    def __init__(
        self,
        store: Callable[[], PerspectiveStore],
        shown: Callable[[], Mapping[str, Any] | None],
        connected: Callable[[], bool],
        present: Callable[..., None],
    ) -> None:
        self.store = store
        self.shown = shown  # the app's last events.perspective, or None
        self.connected = connected
        self.present = present  # presenter.send

    # describe.tree
    def tree(self, node_id: str | None = None) -> list[Node]:
        if node_id is not None:
            raise KeyError(node_id)
        rows = []
        shown = self.shown()
        if shown is not None and self.connected():
            p = shown.get("perspective")
            if isinstance(p, Mapping):
                rows.append(
                    Node(
                        "shown",
                        f"Shown: {p.get('name', '')}",
                        description=_camera_text(p.get("camera")),
                        icon="eye",
                        tooltip=f"In the graph now, after {shown.get('steps', 0)} step(s) of "
                        "the trail. save_perspective keeps it.",
                    )
                )
            else:
                rows.append(Node("shown", "Shown: the plain look", icon="eye"))
        store = self.store()
        for entry in store.entries():
            rows.append(self._saved(store, entry))
        if len(rows) == (1 if rows and rows[0].id == "shown" else 0):
            rows.append(message("none", "No saved perspectives yet"))
        return rows

    def _saved(self, store: PerspectiveStore, entry: Mapping[str, Any]) -> Node:
        file = entry["file"]
        path = str(store.path(file))
        if "error" in entry:
            return Node(
                f"saved:{file}",
                file,
                icon="warning",
                state="problem",
                tooltip=escape(entry["error"]),
                open=path,
            )
        tags = ", ".join(entry.get("tags", []))
        return Node(
            f"saved:{file}",
            entry.get("name") or file,
            description=tags,
            icon="layers",
            tooltip=escape(entry.get("description") or "") or escape(file),
            open=path,
            actions=[SHOW] if self.connected() else [],
        )

    # events.select
    def focus(self, node_id: str) -> dict[str, str]:
        if node_id == "shown":
            shown = self.shown() or {}
            p = shown.get("perspective")
            name = p.get("name", "") if isinstance(p, Mapping) else ""
            return {"kind": "perspective (shown in the graph)", "title": name}
        if node_id.startswith("saved:"):
            file = node_id.split(":", 1)[1]
            return {
                "kind": "perspective",
                "title": file,
                "path": str(self.store().path(file)),
            }
        return {}

    # events.action
    def action(self, node_id: str, action: str) -> dict[str, Any]:
        if node_id.startswith("saved:") and action == SHOW.id:
            file = node_id.split(":", 1)[1]
            try:
                p = self.store().load(file)
            except PerspectiveError as exc:
                raise ValueError(str(exc)) from None
            if not self.connected():
                raise ValueError("qt-graphkit-app is not open on this repository")
            self.present("present.perspective", perspective=to_dict(p))
            return {"message": f"Showing {p.name} in the graph"}
        raise KeyError(f"{node_id}: no action {action!r}")
