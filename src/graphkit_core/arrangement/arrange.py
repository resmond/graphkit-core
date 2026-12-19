"""Which arrangement is shown, which ones a host may offer, and the log of every change (no Qt;
qt-graphkit D70).

An **arrangement** (provisional word) is how a layered graph is laid out and drawn:

- ``flat``: one layer, in the ordinary graph view;
- ``meld``: two layers in one flat view, *stacked* or *woven* (``places``);
- ``stack``: each layer on a plane of its own in space, with the lines between planes.

``stack`` can be switched off (the settings' ``arrangements_space``) and needs a painter (the
host's 3D part, which may be missing). ``available`` says what may be offered now; asking for
``stack`` when it is not available gives ``flat`` with the same places, and a reason the host
can show. Taking 3D out later is: drop the painter, and ``stack`` is never available.

``Arranger`` holds the state: the layered graph, its places, what is shown, the node chosen and
the way back; every change goes through ``ask`` and is logged with who asked (the person, or a
model through the arrangement tools).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from graphkit_core.arrangement.focus import OwnLines, own_lines
from graphkit_core.arrangement.layered import Layered
from graphkit_core.arrangement.places import STACKED, STYLES, Places, Point, Sizes
from graphkit_core.arrangement.steps import Step, WayBack

FLAT, MELD, STACK = "flat", "meld", "stack"
ARRANGEMENTS = (FLAT, MELD, STACK)
PERSON, MODEL = "person", "model"


def available(space_on: bool, painter_present: bool) -> tuple[str, ...]:
    """The arrangements a host may offer: ``stack`` only with the switch on and a painter."""
    return ARRANGEMENTS if space_on and painter_present else (FLAT, MELD)


def why_not_stack(space_on: bool, painter_present: bool) -> str:
    """Why ``stack`` is not available ("" when it is)."""
    if not space_on:
        return "planes in space are switched off in the settings"
    if not painter_present:
        return "this host has no painter for planes in space"
    return ""


@dataclass(frozen=True)
class Shown:
    """What is shown: the arrangement, the layers (depths, lowest first) and the meld's style."""

    kind: str = STACK
    depths: tuple[int, ...] = ()
    style: str = STACKED

    def says(self, layered: Layered) -> str:
        names = [layered.layer_at(k) for k in sorted(self.depths, reverse=True)]
        if self.kind == STACK:
            return f"stack of {len(layered.layers)} planes"
        if self.kind == MELD:
            return f"{' melded with '.join(names)} ({self.style})"
        return names[0] if names else "flat"


@dataclass(frozen=True)
class Asked:
    """One change, as the log keeps it."""

    by: str
    asked: Shown
    shown: Shown
    reason: str = ""  # why what is shown differs from what was asked


@dataclass
class Arranger:
    """The arrangement of one layered graph."""

    layered: Layered
    space_on: bool = True
    painter_present: bool = True
    sizes: Sizes | None = None
    places: Places = field(init=False)
    shown: Shown = field(init=False)
    chosen: str | None = None
    log: list[Asked] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.places = Places(self.layered, self.sizes)
        start = STACK if STACK in self.available() else FLAT
        self.shown = self._normal(Shown(start, self._default_depths(start)))
        self.way = WayBack(lambda i: self.layered.elements[i].layer)

    # ---- what may be shown -----------------------------------------------------------------
    def available(self) -> tuple[str, ...]:
        return available(self.space_on, self.painter_present)

    def set_space(self, on: bool | None = None, painter: bool | None = None) -> Asked | None:
        """The switch or the painter changed; a stack shown falls back to flat (logged)."""
        if on is not None:
            self.space_on = on
        if painter is not None:
            self.painter_present = painter
        if self.shown.kind == STACK and STACK not in self.available():
            return self.ask(STACK, by=PERSON)
        return None

    def _default_depths(self, kind: str) -> tuple[int, ...]:
        top = len(self.layered.layers) - 1
        if kind == STACK:
            return tuple(range(top + 1))
        if kind == MELD:  # the two layers just under the top: query over schema in the chain
            up = max(1, top - 2) if top >= 2 else top
            return (max(0, up - 1), up) if top else (0,)
        return (max(0, top - 2),)

    def _normal(self, s: Shown) -> Shown:
        n = len(self.layered.layers)
        depths = tuple(sorted({k for k in s.depths if 0 <= k < n}))
        if s.kind == STACK:
            depths = tuple(range(n))
        elif s.kind == MELD:
            if len(depths) == 1:  # one layer named: melded with the one below (or above)
                k = depths[0]
                depths = (k - 1, k) if k > 0 else (k, k + 1) if n > 1 else (k,)
            if len(depths) != 2:
                depths = self._default_depths(MELD)
            if len(depths) != 2:
                return Shown(FLAT, depths[:1] or (0,), s.style)
        elif len(depths) != 1:
            depths = depths[-1:] or self._default_depths(FLAT)
        return Shown(s.kind, depths, s.style)

    # ---- changes ---------------------------------------------------------------------------
    def ask(
        self,
        kind: str,
        layers: Iterable[str | int] = (),
        style: str | None = None,
        by: str = PERSON,
    ) -> Asked:
        """Show an arrangement. ``layers`` by name or depth (none: the usual ones); ``style``
        for a meld. What is shown may differ from what was asked; the reason says why."""
        if kind not in ARRANGEMENTS:
            raise ValueError(f"an arrangement is one of {', '.join(ARRANGEMENTS)}, not {kind!r}")
        style = style or self.shown.style
        if style not in STYLES:
            raise ValueError(f"a meld is one of {', '.join(STYLES)}, not {style!r}")
        depths = tuple(self._depth(x) for x in layers) or (
            self.shown.depths if kind != STACK and self.shown.kind == kind else ()
        )
        asked = Shown(kind, depths or self._default_depths(kind), style)
        reason = ""
        shown = asked
        if kind == STACK and STACK not in self.available():
            reason = why_not_stack(self.space_on, self.painter_present) + "; shown flat instead"
            keep = self.shown.depths if self.shown.kind == FLAT else self._default_depths(FLAT)
            shown = Shown(FLAT, keep, style)
        shown = self._normal(shown)
        entry = Asked(by, asked, shown, reason)
        self.shown = shown
        self.log.append(entry)
        return entry

    def _depth(self, layer: str | int) -> int:
        if isinstance(layer, int):
            return layer
        if layer not in self.layered.layers:
            raise ValueError(f"no layer {layer!r}; the layers are {', '.join(self.layered.layers)}")
        return self.layered.depth(layer)

    def flat_places(self) -> dict[str, Point]:
        """The places of what a flat view or meld shows now."""
        return self.places.flat(self.shown.depths, self.shown.style)

    def moved(self, placed: Mapping[str, Point]) -> dict[str, Point]:
        """Places a person gave in the flat view shown now, carried back to every arrangement."""
        if self.shown.kind == STACK:
            raise ValueError("moves are taken back from a flat view or a meld")
        return self.places.take_back(self.shown.depths, placed, self.shown.style)

    def choose(self, node: str | None) -> Step | None:
        """A node clicked (None: beside every node): its own lines stay lit."""
        if node is not None and node not in self.layered.elements:
            raise ValueError(f"no element {node!r}")
        self.chosen = node
        return self.way.go(node) if node is not None else None

    def lit(self) -> OwnLines | None:
        return own_lines(self.layered, self.chosen) if self.chosen is not None else None

    def visible(self) -> list[str]:
        """The elements of the layers shown now."""
        return self.layered.only(self.shown.depths)

    def describe(self) -> dict:
        """What is shown and what may be, for a model and for tests."""
        s = self.shown
        lit = self.lit()
        return {
            "shown": {
                "arrangement": s.kind,
                "layers": [self.layered.layer_at(k) for k in sorted(s.depths, reverse=True)],
                "style": s.style if s.kind == MELD else None,
                "says": s.says(self.layered),
            },
            "available": list(self.available()),
            "stack_unavailable": why_not_stack(self.space_on, self.painter_present),
            "layers": list(self.layered.layers),
            "styles": list(STYLES),
            "elements": len(self.layered.elements),
            "links": len(self.layered.links),
            "chosen": self.chosen,
            "own_lines": len(lit.links) if lit else None,
            "last": [
                {"by": a.by, "shown": a.shown.says(self.layered), "reason": a.reason}
                for a in self.log[-5:]
            ],
        }
