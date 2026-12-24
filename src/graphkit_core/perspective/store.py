"""Saved perspectives: one TOML file per perspective in a folder, named by its slug.

store = PerspectiveStore(work_items_root / "perspectives")
store.save(perspective, camera, name="Calls into DocumentObject", tags=["test-bed"])
store.load("calls-into-documentobject")
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from graphkit_core.perspective.camera import Camera
from graphkit_core.perspective.format import Perspective, PerspectiveError, load, loads
from graphkit_core.perspective.write import dumps, to_dict


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not s:
        raise PerspectiveError("name: needs letters or digits")
    return s


class PerspectiveStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def path(self, name: str) -> Path:
        return self.root / f"{slug(name)}.toml"

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.toml")) if self.root.is_dir() else []

    def entries(self) -> list[dict[str, Any]]:
        """Each saved perspective: its file name, name, description and tags (unreadable files
        say why)."""
        out = []
        for stem in self.names():
            try:
                p = self.load(stem)
            except PerspectiveError as exc:
                out.append({"file": stem, "error": str(exc)})
                continue
            out.append(
                {"file": stem, "name": p.name, "description": p.description, "tags": list(p.tags)}
            )
        return out

    def load(self, name: str) -> Perspective:
        path = self.path(name)
        if not path.is_file():
            raise PerspectiveError(f"no saved perspective {name!r}; saved: {self.names()}")
        try:
            return load(path)
        except PerspectiveError as exc:
            raise PerspectiveError(f"{path.name}: {exc}") from None

    def save(
        self,
        perspective: Perspective,
        camera: Camera | None = None,
        name: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        overwrite: bool = False,
    ) -> Path:
        """Write ``perspective`` (renamed, described and tagged as given) with ``camera``;
        returns the file. An existing file is replaced only with ``overwrite``."""
        p = replace(
            perspective,
            name=name or perspective.name,
            description=perspective.description if description is None else description,
            tags=perspective.tags if tags is None else tuple(tags),
        )
        path = self.path(p.name)
        if path.exists() and not overwrite:
            raise PerspectiveError(f"{path.name} exists; save with overwrite to replace it")
        self.root.mkdir(parents=True, exist_ok=True)
        text = dumps(to_dict(p, camera, chosen=True))
        loads(text)  # written only if it reads back
        path.write_text(text, encoding="utf-8")
        return path
