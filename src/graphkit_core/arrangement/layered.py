"""A layered graph: elements that each stand on one layer, and links from what is derived to what
it is derived from (no Qt; qt-graphkit D70).

Any graph can be arranged once its nodes say their layer and its links say "derived from". The
layers are listed from the top down (what is shown first, what it comes from last); ``depth``
counts from the bottom, so depth 0 is the farthest plane of a stack.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class LayeredError(ValueError):
    """A layered graph that does not hold together (an unknown layer or element)."""


@dataclass(frozen=True)
class Element:
    """One element: its id, its layer, a short name and what it says (a few lines)."""

    id: str
    layer: str
    name: str
    says: tuple[str, ...] = ()


@dataclass(frozen=True)
class Link:
    """``derived`` is derived from ``source``; ``how`` names the link (e.g. "stored as")."""

    derived: str
    source: str
    how: str = ""


@dataclass
class Layered:
    """The layers (top down), the elements and the links."""

    layers: tuple[str, ...]
    elements: dict[str, Element] = field(default_factory=dict)
    links: list[Link] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.layers = tuple(self.layers)
        if len(set(self.layers)) != len(self.layers):
            raise LayeredError("a layer is named twice")
        for e in self.elements.values():
            if e.layer not in self.layers:
                raise LayeredError(f"{e.id}: no layer {e.layer!r}")
        for link in self.links:
            for end in (link.derived, link.source):
                if end not in self.elements:
                    raise LayeredError(f"a link names no element {end!r}")

    # ---- layers ---------------------------------------------------------------------------
    def depth(self, layer: str) -> int:
        """The layer's place from the bottom: 0 is the lowest (the farthest plane)."""
        return len(self.layers) - 1 - self.layers.index(layer)

    def layer_at(self, depth: int) -> str:
        return self.layers[len(self.layers) - 1 - depth]

    def depth_of(self, element: str) -> int:
        return self.depth(self.elements[element].layer)

    def ids(self, depth: int) -> list[str]:
        """The elements on the layer at this depth, in the order they were given."""
        layer = self.layer_at(depth)
        return [i for i, e in self.elements.items() if e.layer == layer]

    # ---- links ----------------------------------------------------------------------------
    def derived_from(self, element: str) -> list[tuple[str, str]]:
        """(source, how) of each link that leaves ``element``."""
        return [(k.source, k.how) for k in self.links if k.derived == element]

    def derived_into(self, element: str) -> list[str]:
        """What is derived from ``element``."""
        return [k.derived for k in self.links if k.source == element]

    def walk(self, start: str) -> Iterator[str]:
        """Everything reached down the links from ``start`` (start first), breadth first."""
        seen, todo = {start}, [start]
        while todo:
            a = todo.pop(0)
            yield a
            for b, _ in self.derived_from(a):
                if b not in seen:
                    seen.add(b)
                    todo.append(b)

    # ---- files ----------------------------------------------------------------------------
    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Layered:
        """``{"layers": [...top down], "elements": [{id, layer, name, says}], "links":
        [[derived, source, how], ...]}``."""
        elements = {}
        for e in data.get("elements", ()):
            elements[str(e["id"])] = Element(
                str(e["id"]), str(e["layer"]), str(e.get("name", e["id"])), tuple(e.get("says", ()))
            )
        links = [Link(str(a), str(b), str(how)) for a, b, how in data.get("links", ())]
        return cls(tuple(data["layers"]), elements, links)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "layers": list(self.layers),
            "elements": [
                {"id": e.id, "layer": e.layer, "name": e.name, "says": list(e.says)}
                for e in self.elements.values()
            ],
            "links": [[k.derived, k.source, k.how] for k in self.links],
        }

    @classmethod
    def load(cls, path: Path) -> Layered:
        return cls.from_mapping(json.loads(Path(path).read_text(encoding="utf-8")))

    def only(self, depths: Iterable[int]) -> list[str]:
        """The elements on these layers (by depth), lowest layer first."""
        out: list[str] = []
        for k in sorted(set(depths)):
            out += self.ids(k)
        return out

    def links_among(self, ids: Sequence[str]) -> list[Link]:
        wanted = set(ids)
        return [k for k in self.links if k.derived in wanted and k.source in wanted]
