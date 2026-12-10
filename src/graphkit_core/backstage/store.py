"""Tuning sets: named, saved collections of tunings (D32).

A tuning set is one TOML file in a folder, named by its slug. It keeps the tunings in the
order they were made (path, before, after, when), the view settings they led to and, when a
perspective was in use, that perspective as it stood (its own file form, beside the set as
``<slug>.perspective.toml``, so it can be opened like any saved perspective):

    name = "Coin3D poses, roomier"
    description = "..."
    perspective = "called-by"

    [view.steps]
    out = 1000
    ...

    [[tunings]]
    path = "pose.clear.x"
    before = 80
    after = 120
    at = "2026-12-09T18:02:11+00:00"
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.backstage.tuning import Backstage, Tuning, TuningError
from graphkit_core.perspective.format import PerspectiveError, parse
from graphkit_core.perspective.settings import SettingsError, parse_settings
from graphkit_core.perspective.store import slug
from graphkit_core.perspective.write import _value, dumps

SUFFIX = ".perspective.toml"


@dataclass(frozen=True)
class TuningSet:
    name: str
    description: str = ""
    tunings: tuple[Tuning, ...] = ()
    backstage: Backstage = field(default_factory=Backstage)

    def describe(self) -> dict[str, Any]:
        """A short form for people and models: the paths changed, in order, with how often."""
        counts: dict[str, int] = {}
        for t in self.tunings:
            counts[t.path] = counts.get(t.path, 0) + 1
        p = self.backstage.perspective
        return {
            "name": self.name,
            "description": self.description,
            "perspective": p.get("name") if p else None,
            "tunings": len(self.tunings),
            "paths": counts,
        }


def _toml(ts: TuningSet) -> str:
    head = [f"name = {_value(ts.name)}"]
    if ts.description:
        head.append(f"description = {_value(ts.description)}")
    p = ts.backstage.perspective
    if p is not None:
        head.append(f"perspective = {_value(p.get('name', ''))}")
    parts = ["\n".join(head)]
    for section, values in ts.backstage.settings.to_dict().items():
        body = "\n".join(f"{k} = {_value(v)}" for k, v in values.items())
        parts.append(f"[view.{section}]\n{body}")
    for t in ts.tunings:
        body = "\n".join(f"{k} = {_value(v)}" for k, v in t.to_dict().items() if v is not None)
        parts.append(f"[[tunings]]\n{body}")
    return "\n\n".join(parts) + "\n"


class TuningStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def path(self, name: str) -> Path:
        return self.root / f"{slug(name)}.toml"

    def names(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.stem for p in self.root.glob("*.toml") if not p.name.endswith(SUFFIX))

    def save(
        self,
        name: str,
        tunings: Iterable[Tuning],
        backstage: Backstage,
        description: str = "",
        overwrite: bool = False,
    ) -> Path:
        """Write the set (and its perspective beside it); returns the set's file."""
        path = self.path(name)
        if path.exists() and not overwrite:
            raise FileExistsError(f"{path.name}: a tuning set of that name exists")
        self.root.mkdir(parents=True, exist_ok=True)
        ts = TuningSet(name, description, tuple(tunings), backstage)
        path.write_text(_toml(ts), encoding="utf-8")
        side = self.root / f"{slug(name)}{SUFFIX}"
        if backstage.perspective is not None:
            side.write_text(dumps(backstage.perspective), encoding="utf-8")
        elif side.exists():
            side.unlink()
        return path

    def load(self, name: str) -> TuningSet:
        path = self.path(name)
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise TuningError(f"{path.name}: not valid TOML: {exc}") from None
        try:
            settings = parse_settings(data.get("view", {}))
        except SettingsError as exc:
            raise TuningError(f"{path.name}: view.{exc}") from None
        perspective = None
        side = self.root / f"{slug(name)}{SUFFIX}"
        if side.exists():
            perspective = tomllib.loads(side.read_text(encoding="utf-8"))
            try:
                parse(perspective)
            except PerspectiveError as exc:
                raise TuningError(f"{side.name}: {exc}") from None
        tunings = tuple(
            Tuning(
                t["path"],
                t.get("before"),
                t.get("after"),
                t.get("perspective"),
                t.get("at", ""),
            )
            for t in data.get("tunings", [])
        )
        return TuningSet(
            data.get("name", name),
            data.get("description", ""),
            tunings,
            Backstage(perspective, settings),
        )

    def entries(self) -> list[dict[str, Any]]:
        out = []
        for n in self.names():
            try:
                out.append({"file": n, **self.load(n).describe()})
            except (TuningError, OSError) as exc:
                out.append({"file": n, "error": str(exc)})
        return out
