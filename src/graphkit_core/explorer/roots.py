"""The list of repositories and folders: its order, names, colours and file (brief, sections 1, 8).

The order is the owner's. ``Roots`` never changes in place: each change gives a new one.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from graphkit_core.explorer.words import shown
from graphkit_core.perspective.palette import palette

# the repositories' own colours, in this order; none is the accent of a panel family
SWATCHES = ("cyan", "magenta", "lime", "indigo", "gold", "vermilion", "olive", "purple")
FILE = "explorer.json"


@dataclass(frozen=True)
class Root:
    path: str  # absolute, links resolved
    colour: str = SWATCHES[0]  # a swatch's name

    @property
    def hex(self) -> str:
        return palette().hex_of(self.colour) or "#808080"


@dataclass(frozen=True)
class Roots:
    items: tuple[Root, ...] = ()
    active: str = ""  # a root's path

    def __post_init__(self) -> None:
        if self.active not in self.paths:
            object.__setattr__(self, "active", self.items[0].path if self.items else "")

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(r.path for r in self.items)

    def get(self, path: str) -> Root | None:
        return next((r for r in self.items if r.path == path), None)

    # ---- names -------------------------------------------------------------------------------
    def names(self) -> dict[str, str]:
        """Each root's name, by its path; two of one name also say the folder above."""
        parts = {p: [x for x in p.split(os.sep) if x] or [os.sep] for p in self.paths}
        out, depth = {p: shown(x[-1]) for p, x in parts.items()}, 1
        deepest = max((len(x) for x in parts.values()), default=0)
        while depth < deepest:
            many = Counter(out.values())
            same = [p for p, name in out.items() if many[name] > 1]
            if not same:
                break
            depth += 1
            for p in same:
                above = "/".join(parts[p][-depth:-1])
                if above:
                    out[p] = shown(f"{parts[p][-1]} ({above})")
        return out

    def name(self, path: str) -> str:
        return self.names().get(path) or shown(os.path.basename(path)) or path

    def named(self, name: str) -> Root | None:
        """The root of this name (None: there is none)."""
        found = [p for p, n in self.names().items() if n == name]
        return self.get(found[0]) if len(found) == 1 else None

    # ---- changes -----------------------------------------------------------------------------
    def add(self, path: str) -> Roots:
        """With this one at the end; as it was when the path is already there."""
        path = resolved(path)
        if self.get(path):
            return self
        return replace(self, items=(*self.items, Root(path, self.next_colour())))

    def next_colour(self) -> str:
        used = Counter(r.colour for r in self.items)
        return min(SWATCHES, key=lambda s: (used[s], SWATCHES.index(s)))

    def remove(self, path: str) -> Roots:
        return replace(self, items=tuple(r for r in self.items if r.path != path))

    def move(self, path: str, by: int) -> Roots:
        items = list(self.items)
        at = next((i for i, r in enumerate(items) if r.path == path), None)
        if at is None or not 0 <= at + by < len(items):
            return self
        items.insert(at + by, items.pop(at))
        return replace(self, items=tuple(items))

    def colour(self, path: str, swatch: str) -> Roots:
        if swatch not in SWATCHES:
            raise ValueError(f"{swatch} is not one of the repositories' colours")
        return replace(
            self,
            items=tuple(replace(r, colour=swatch) if r.path == path else r for r in self.items),
        )

    def activate(self, path: str) -> Roots:
        return replace(self, active=path) if self.get(path) else self


def resolved(path: str) -> str:
    return os.path.realpath(os.path.expanduser(path))


# ---- the file ---------------------------------------------------------------------------------
class RootsFile:
    """``explorer.json``. One that cannot be read is put aside, never written over."""

    def __init__(self, folder: Path) -> None:
        self.path = Path(folder) / FILE
        self.problem = ""  # for the panel
        self._keep = False  # the damaged file could not be put aside

    def load(self) -> Roots:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return _parse(data)
        except FileNotFoundError:
            return Roots()
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        bad = self.path.with_name(FILE + ".bad")
        try:
            os.replace(self.path, bad)
            self.problem = f"The list could not be read. It was kept as {bad.name}."
        except OSError:
            self._keep = True
            self.problem = f"{FILE} could not be read, so changes to the list are not kept."
        return Roots()

    def save(self, roots: Roots) -> bool:
        if self._keep:
            return False
        data = {
            "version": 1,
            "active": roots.active,
            "roots": [{"path": r.path, "colour": r.colour} for r in roots.items],
        }
        tmp = self.path.with_name(FILE + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            self.problem = f"The list could not be kept: {exc.strerror or exc}."
            return False
        return True


def _parse(data: object) -> Roots:
    if not isinstance(data, dict) or not isinstance(data["roots"], list):
        raise ValueError("not a list of roots")
    items: list[Root] = []
    for entry in data["roots"]:
        path, colour = entry["path"], entry.get("colour")
        if not isinstance(path, str) or not os.path.isabs(path):
            raise ValueError("a root without a path")
        if path in {r.path for r in items}:
            continue
        if colour not in SWATCHES:
            colour = Roots(tuple(items)).next_colour()
        items.append(Root(path, colour))
    active = data.get("active")
    return Roots(tuple(items), active if isinstance(active, str) else "")


def colours(roots: Sequence[Root]) -> dict[str, str]:
    return {r.path: r.hex for r in roots}
