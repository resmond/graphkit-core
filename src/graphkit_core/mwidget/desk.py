"""MPanels: MWidgets placed on a desk (no Qt; qt-graphkit D69).

A **desk** is the window's working area. Each **surface** on it is an MWidget shown as a panel,
with a **placement** beside its state of showing (``mwidget.state``): *docked* (in its area of the
window: left, centre, right or bottom, sharing it with the others shown there), *floating* (over
the desk, where it was put; ``landing`` says where it would dock if let go there) or *shrunk*
(floating, smaller, held at an anchor). A surface holds **sections** in columns; a section folds
(accordion), is torn out into a surface of its own, is put beside or below another surface's
sections and goes home again. A section shows the same data wherever it stands (its ``context``).

Everything is in fractions of the desk, so a layout survives a resize, and every change is an
**op** (a dict) applied by ``Desk.apply`` and logged: what a person does by hand, what a guide
does and what a script does later are the same ops, and the log replays.

Also here, because every panel shares them: **attention** in three layers (the person's choice,
else a guide's step, else the rule: mostly covered by the front floating surface is low), the
desk's **look** (density and motion: intent, read by the rules here), the person's **theme**
(scheme and tone: presentation's choice, only kept and logged here; ``design`` reads it, the rules
here never do), the **desk view** (zoom and pan: zoomed out, the desk is
bigger than the screen and surfaces can be parked outside the home area) and the **subject** (the
item every panel marks, and each item's **emphasis**: subject, related, faded or plain).

**The boundary (2026-12-19).** What is meant is said in closed words, never in colours:
``Desk.intent`` gives a surface's placement, area, attention, folds, family, font, density and
motion; ``Desk.emphasis`` gives an item's emphasis. ``design`` (the presentation side) turns those
words and the theme into colours, sizes and style sheets. Nothing in this module imports
``design`` (an import contract), and no colour is spelt here (a test).

**One kind (D88).** A panel is described as a card is: every surface has an MWidget spec whose
description (``components.describe``) the engine that arranges components reads. A surface is
registered from a spec (``register_spec``), or its spec is built from what ``register`` is given
(``Desk.specs``, ``Desk.described``, ``Desk.components``). ``Desk.level`` says how much of a
surface shows in the one set of words (``components.levels``). An op may say who it is ``by``
(hand, agent, script, rule; the hand unless said); the desk keeps who set what last
(``Desk.set_by``), in memory only: neither the kept layout nor an op without it changes.
**What the person set stands** (D89): an op by a script or an agent that would change it raises
``Refused``, and nothing moves. It holds until the person changes it or asks for the default.

Words (provisional): placement, tone, desk view, surface, section. Promoted from the whiteboard
draft (2026-12-18).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from graphkit_core.components import words as W
from graphkit_core.components.describe import Description
from graphkit_core.components.door import told
from graphkit_core.components.engine import Said, Verb
from graphkit_core.components.levels import DESK, FOLD, level_of
from graphkit_core.components.values import left_by, refusal
from graphkit_core.mwidget.forms import least_lines
from graphkit_core.mwidget.kinds import PANEL_TAKES, described
from graphkit_core.mwidget.layout import Layout
from graphkit_core.mwidget.spec import Spec

PLACEMENTS = ("docked", "floating", "shrunk")
FOLDS = ("open", "folded")
ANCHORS = ("top-left", "top-centre", "top-right", "bottom-left", "bottom-right")
AREAS = ("left", "centre", "right", "bottom")
AREA_SIZES = {"left": 0.2, "right": 0.26, "bottom": 0.3}  # shares of the desk, as a start
AREA_LEAST, AREA_MOST = 0.08, 0.7
SIDES = ("left", "right", "bottom")  # where a person may dock a panel; the centre is the graph's
EDGE_REACH = (
    0.03  # of the desk as shown: this near an edge with nothing docked, a panel docks there
)
SPLIT_LEAST = 0.15  # the least share either of two neighbours keeps of their room
ATTENTION = ("low", "medium", "high")
LOOK = {"density": ("comfortable", "compact"), "motion": ("on", "reduced")}  # intent
THEME = {"scheme": ("dark", "medium", "light"), "tone": ("one", "attention")}  # presentation's
STYLE = 2  # the look a layout was kept under: 2, one shade for all panels (qt-graphkit D79)
EMPHASIS = ("subject", "related", "faded", "plain")
COVERED = 0.3  # more of a surface than this under the front floating one: low (a guess, to try)
FONT_STEP, FONT_LEAST, FONT_MOST = 1.1, 0.4, 3.0
TEXT_LEAST, TEXT_MOST = 0.5, 2.0  # the text of everything around the graph, all of it at once
ZOOM_STEP, ZOOM_LEAST, ZOOM_MOST = 1.15, 0.2, 2.0
WHEEL_PAN = 0.08  # of the desk: how far one notch of the wheel moves it
HOME_VIEW = {"zoom": 1.0, "x": 0.0, "y": 0.0}
TAKES = PANEL_TAKES  # the verbs every surface takes (``kinds``: a panel)
# what a spec's ``register`` block may give a surface, beside what a host reads there itself
REGISTER = ("family", "float_at", "shrink", "anchor")
# which terms an op sets, on the thing its argument names: who set them last is kept (``set_by``)
_SHOWN = (("surface", W.STANDING), ("surface", W.SHOWING))
SETS: dict[str, tuple[tuple[str, str], ...]] = {
    "show": (("surface", W.SHOWING),),
    "hide": (("surface", W.SHOWING),),
    "dock": (("surface", W.AT), *_SHOWN),
    "float": _SHOWN,
    "grow": _SHOWN,
    "shrink": _SHOWN,
    "move": (("surface", W.AT),),
    "size": (("surface", W.SIZE),),
    "split": (("surface", W.SIZE), ("after", W.SIZE)),
    "area": (("area", W.SIZE),),
    "fold": (("section", W.SHOWING),),
    "unfold": (("section", W.SHOWING),),
    "tear": (("section", W.AT),),
    "put": (("section", W.AT),),
    "home": (("section", W.AT),),
    "attention": (("surface", W.ATTENDING),),
}


class Turning:
    """The wheel in whole notches: a touchpad sends a turn in small parts, and one that changes
    direction starts over."""

    def __init__(self) -> None:
        self._left = 0.0

    def steps(self, turn: float) -> int:
        self._left = turn if turn * self._left < 0 else self._left + turn
        steps = int(self._left / 120)
        self._left -= steps * 120
        return steps


class LayoutError(ValueError):
    """An op that cannot be done (an unknown surface, a value out of range)."""


class Refused(LayoutError):
    """A change that was not made because of who set what stands (``said``, ``op``). The same op
    by the person's hand is let through: that is what allowing it is."""

    def __init__(self, said: Said, op: dict[str, Any], title: str = "") -> None:
        super().__init__(told(said, title))
        self.said, self.op, self.title = said, dict(op), title or said.target

    @property
    def by(self) -> str:
        return self.op.get("by", W.HAND)

    @property
    def allowed(self) -> dict[str, Any]:
        """The op that makes the change after all: the person's own."""
        return {**self.op, "by": W.HAND}


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    def at(self, x: float, y: float) -> Rect:
        return Rect(x, y, self.w, self.h)

    def overlap(self, other: Rect) -> float:
        """The share of this rect's area that ``other`` covers."""
        w = max(0.0, min(self.x + self.w, other.x + other.w) - max(self.x, other.x))
        h = max(0.0, min(self.y + self.h, other.y + other.h) - max(self.y, other.y))
        return (w * h) / (self.w * self.h) if self.w * self.h else 0.0


@dataclass
class Section:
    id: str
    title: str
    home: str  # the surface it was registered in
    fold: str = "open"
    context: str = ""  # the data it shows, the same wherever it goes
    weight: int = 1  # its share of a column's height when open, against the other open ones


@dataclass
class Surface:
    id: str
    title: str
    area: str = "centre"  # where it docks: as registered, else where it was docked last
    home_area: str = ""  # as registered
    weight: float = 1.0  # its share of its area, against the others docked there
    columns: list[list[str]] = field(default_factory=list)
    standard: list[list[str]] = field(default_factory=list)  # its columns as registered
    placement: str = "docked"
    rect: Rect | None = None  # where it floats, full size; None: not placed yet
    shrink: tuple[float, float] = (0.8, 0.75)
    anchor: str = "top-left"  # what a shrunk surface holds on to
    float_at: tuple[str, float, float] | None = None  # first float: (anchor, w, h) in the centre
    made: bool = False  # made by tearing a section out: goes away when empty
    options: dict[str, Any] = field(default_factory=dict)  # the person's, e.g. {"font": 1.2}
    family: str = ""  # which kind of panel: its accent strip (design.FAMILY)
    attention: str = "auto"  # the person's layer: auto, or low / medium / high
    shown: bool = True
    standard_shown: bool = True
    standard_placement: str = "docked"  # how it stands as registered: docked or floating

    def sections(self) -> list[str]:
        return [s for col in self.columns for s in col]


@dataclass
class Desk:
    surfaces: list[Surface] = field(default_factory=list)  # z-order: later is in front
    sections: dict[str, Section] = field(default_factory=dict)
    log: list[dict[str, Any]] = field(default_factory=list)
    order: list[str] = field(default_factory=list)  # registration order: the standard z-order
    stand: list[str] = field(default_factory=list)  # the order in which docked ones share an area
    prefs: dict[str, Any] = field(default_factory=dict)  # "<section>.<key>": travel with it
    sizes: dict[str, float] = field(default_factory=lambda: dict(AREA_SIZES))
    guide: list[str] | None = None  # a guide's step: these surfaces high; None: no guide
    guide_active: list[str] = field(default_factory=list)  # in the guide's talk: medium
    look: dict[str, str] = field(default_factory=lambda: {"density": "comfortable", "motion": "on"})
    theme: dict[str, str] = field(default_factory=lambda: {"scheme": "dark", "tone": "one"})
    text: float = 1.0  # the size of all text around the graph; a surface's own font is on top
    view: dict[str, float] = field(default_factory=lambda: dict(HOME_VIEW))
    subject: str = ""  # the item every panel marks; "" for none
    specs: dict[str, Spec] = field(default_factory=dict)  # each registered surface's spec (D88)
    by: dict[tuple[str, str], str] = field(default_factory=dict)  # (thing, term): who set it last

    # ---- registering (not ops: the window's own shape) ----------------------------------------
    def register(
        self,
        id: str,
        title: str,
        columns: list[list[tuple]] | None = None,
        *,
        area: str = "centre",
        shown: bool = True,
        shrink: tuple[float, float] = (0.8, 0.75),
        anchor: str = "top-left",
        float_at: tuple[str, float, float] | None = None,
        context: str = "",
        family: str = "",
        placement: str = "docked",
    ) -> Surface:
        """A surface and its sections: ``columns`` are lists of (section id, title) or (id,
        title, weight); without them the surface holds one section of its own id.
        ``placement``: how it stands until the person changes that, docked or floating."""
        if area not in AREAS:
            raise LayoutError(f"area is one of {', '.join(AREAS)}")
        if placement not in PLACEMENTS[:2]:
            raise LayoutError(f"placement is one of {', '.join(PLACEMENTS[:2])}")
        columns = columns or [[(id, title)]]
        cols = [[x[0] for x in col] for col in columns]
        s = Surface(id, title, area, columns=[list(c) for c in cols],
                    standard=[list(c) for c in cols],
                    home_area=area, shrink=tuple(shrink), anchor=anchor, float_at=float_at,
                    family=family, shown=shown, standard_shown=shown,
                    placement=placement, standard_placement=placement)  # fmt: skip
        self.surfaces.append(s)
        self.order.append(id)
        self.stand.append(id)
        for col in columns:
            for x in col:
                w = x[2] if len(x) > 2 else 1
                self.sections[x[0]] = Section(x[0], x[1], id, context=context, weight=w)
        self.specs[id] = Spec(id, title, place=area, describes=_implied(s))
        return s

    def register_spec(self, spec: Spec, columns: list[list[tuple]] | None = None, **register):
        """A surface from an MWidget spec: a panel is a card that stands on the desk. What its
        ``describes`` block says of where it stands (a side of the desk), of the level it starts
        at and of how it stands (the first way named) decides its area, whether it is shown and
        whether it floats, and its ``register`` block gives the options a description has no
        word for (``REGISTER``), unless ``register`` (the options of ``register``) says so. A
        spec without the block is described by what registering implies."""
        d = spec.describes
        for word in REGISTER:
            if word in spec.register:
                value = spec.register[word]
                register.setdefault(word, tuple(value) if isinstance(value, list) else value)
        if d is not None:
            if d.at in AREAS:
                register.setdefault("area", d.at)
            if d.starts:
                register.setdefault("shown", W.above(d.starts, W.AWAY))
            if d.stands[:1] == (W.FLOATING,):
                register.setdefault("placement", "floating")
        s = self.register(spec.id, spec.title, columns, **register)
        if d is not None:
            self.specs[spec.id] = spec
        return s

    def first_places(self) -> None:
        """Each surface that floats and has no place yet gets its first one, by the areas as they
        are now. A host calls it once its panels are registered: a place then stays where it is
        when a side grows later, as one given by an op does."""
        for s in self.surfaces:
            if s.placement != "docked" and s.rect is None:
                s.rect = self._first_float(s)

    # ---- reading --------------------------------------------------------------------------------
    def surface(self, id: str) -> Surface:
        for s in self.surfaces:
            if s.id == id:
                return s
        raise LayoutError(f"no surface {id!r}")

    def where(self, sec: str) -> tuple[Surface, int, int]:
        for s in self.surfaces:
            for c, col in enumerate(s.columns):
                if sec in col:
                    return s, c, col.index(sec)
        raise LayoutError(f"section {sec!r} is nowhere")

    def away(self, sec: str) -> bool:
        return self.where(sec)[0].id != self.sections[sec].home

    def docked(self) -> dict[str, Rect]:
        """Where each shown docked surface stands: the bottom area across the whole desk, the
        left and right areas above it, the centre between; surfaces in one area share it (side
        areas one above the other, the bottom side by side) by their weights."""
        by: dict[str, list[Surface]] = {a: [] for a in AREAS}
        for s in sorted(self.surfaces, key=lambda s: self._stands(s.id)):
            if s.shown and s.placement == "docked":
                by[s.area].append(s)
        bottom = self.sizes["bottom"] if by["bottom"] else 0.0
        left = self.sizes["left"] if by["left"] else 0.0
        right = self.sizes["right"] if by["right"] else 0.0
        top_h = 1.0 - bottom
        boxes = {
            "left": Rect(0.0, 0.0, left, top_h),
            "right": Rect(1.0 - right, 0.0, right, top_h),
            "centre": Rect(left, 0.0, 1.0 - left - right, top_h),
            "bottom": Rect(0.0, top_h, 1.0, bottom),
        }
        out: dict[str, Rect] = {}
        for area, items in by.items():
            box = boxes[area]
            whole, at = sum(s.weight for s in items), 0.0
            for s in items:
                part = s.weight / whole
                if area in ("left", "right"):
                    out[s.id] = Rect(box.x, box.y + box.h * at, box.w, box.h * part)
                else:
                    out[s.id] = Rect(box.x + box.w * at, box.y, box.w * part, box.h)
                at += part
        return out

    def beside(self, area: str) -> list[str]:
        """The surfaces that share an area now, in their order."""
        some = (s.id for s in self._docked_in(area))
        return sorted(some, key=self._stands)

    def landing(self, id: str, x: float, y: float) -> tuple[dict[str, Any], Rect] | None:
        """Where the surface would dock if it were let go with the pointer at (x, y) of the desk:
        the op that does it, and the place it would take. None: it stays floating. At an edge where
        nothing is docked it takes that side; over a docked one it goes before or after that. At
        100% past an edge is at the edge; zoomed, out there is room to park."""
        s = self.surface(id)
        if s.made or s.home_area not in SIDES:
            return None
        spot = self._spot(id, float(x), float(y))
        if spot is None:
            return None
        area, before = spot
        op = {"op": "dock", "surface": id, "area": area, "before": before}
        was = (s.placement, s.shown, s.area, s.weight, list(self.stand))
        try:
            self._dock_at(s, area, before)
            return op, self.docked()[id]
        finally:
            s.placement, s.shown, s.area, s.weight, self.stand = was

    def _spot(self, id: str, x: float, y: float) -> tuple[str, str] | None:
        if self.at_home():
            x, y = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
        elif not (0 <= x <= 1 and 0 <= y <= 1):
            return None
        reach = EDGE_REACH / self.view["zoom"]
        near = {"left": x, "right": 1 - x, "bottom": 1 - y}
        for area in sorted(SIDES, key=near.__getitem__):
            if near[area] <= reach and not [k for k in self.beside(area) if k != id]:
                return area, ""
        for other, r in self.docked().items():
            area = self.surface(other).area
            if other == id or area not in SIDES:
                continue
            if r.x <= x <= r.x + r.w and r.y <= y <= r.y + r.h:
                along = (x - r.x) / r.w if area == "bottom" else (y - r.y) / r.h
                if along < 0.5:
                    return area, other
                after = [k for k in self.beside(area) if k != id]
                k = after.index(other) + 1
                return area, after[k] if k < len(after) else ""
        return None

    def centre(self) -> Rect:
        """The centre area as it is now (where a surface floats first)."""
        left = self.sizes["left"] if any(self._docked_in("left")) else 0.0
        right = self.sizes["right"] if any(self._docked_in("right")) else 0.0
        bottom = self.sizes["bottom"] if any(self._docked_in("bottom")) else 0.0
        return Rect(left, 0.0, 1.0 - left - right, 1.0 - bottom)

    def home_rect(self, id: str) -> Rect:
        """Where the surface stands docked now (its area's share; if it is not docked or not
        shown, where it would stand if it were)."""
        s = self.surface(id)
        d = self.docked()
        if id in d:
            return d[id]
        was, shown = s.placement, s.shown
        s.placement, s.shown = "docked", True
        try:
            return self.docked()[id]
        finally:
            s.placement, s.shown = was, shown

    def rect(self, id: str) -> Rect:
        """Where the surface is drawn now, in fractions of the desk."""
        s = self.surface(id)
        if s.placement == "docked":
            return self.home_rect(id)
        full = s.rect or self._first_float(s)
        if s.placement == "floating":
            return full
        w, h = full.w * s.shrink[0], full.h * s.shrink[1]
        dx = {"top-centre": (full.w - w) / 2, "top-right": full.w - w, "bottom-right": full.w - w}
        dy = {"bottom-left": full.h - h, "bottom-right": full.h - h}
        return Rect(full.x + dx.get(s.anchor, 0.0), full.y + dy.get(s.anchor, 0.0), w, h)

    def visible(self) -> list[str]:
        return [s.id for s in self.surfaces if s.shown]

    # ---- one kind: what the engine that arranges components reads (D88) -------------------------
    def described(self, id: str) -> Description:
        """A surface's description (its spec's; for one torn out, what that implies) holding the
        sections it has now, or a section's: it folds to its title."""
        for s in self.surfaces:
            if s.id == id:
                spec = self.specs.get(id)
                d = spec.description if spec is not None else _implied(s)
                return replace(d, owns=tuple(x for x in s.sections() if x != id))
        if id in self.sections:
            fold = self.sections[id].fold
            return Description(
                role="group", shows=(W.STRIP, W.OPEN), starts=level_of(FOLD, fold).level
            )
        raise LayoutError(f"no surface or section {id!r}")

    def components(self) -> dict[str, Description]:
        """Every surface and every section that is not its surface's only one, each with its
        description: what an engine is given (``components.engine.Engine``)."""
        ids = [s.id for s in self.surfaces]
        ids += [x for s in self.surfaces for x in s.sections() if x not in ids]
        return {i: self.described(i) for i in ids}

    def level(self, id: str, held: bool = False) -> str:
        """How much of a surface or a section shows, in the one set of words. ``held``: the host
        keeps the shown surface out of sight for now."""
        if id in self.sections and id not in (s.id for s in self.surfaces):
            return level_of(FOLD, self.sections[id].fold).level
        s = self.surface(id)
        word = "hidden" if not s.shown else "held" if held else s.placement
        return level_of(DESK, word if word in ("hidden", "held", "shrunk") else "shown").level

    def set_by(self, thing: str, term: str) -> str:
        """Who set a term of a surface, a section or an area last by an op: hand, agent, script
        or rule; "": no op has since the start (it is as registered, or as kept from before)."""
        return self.by.get((thing, term), "")

    def release(self, thing: str, term: str) -> None:
        """What the person set there lets go: a host that keeps what releases it (the engine
        that arranges components: the work moved on) says so, and a rule may change it again."""
        self.by.pop((thing, term), None)

    # ---- attention: person > guide > rule -------------------------------------------------------
    def covered(self, id: str) -> float:
        """How much of the surface (share of its area) the front-most floating one covers."""
        shown = [s for s in self.surfaces if s.shown]
        front = next((s for s in reversed(shown) if s.placement != "docked"), None)
        me = self.surface(id)
        if front is None or front is me or me not in shown:
            return 0.0
        if shown.index(me) > shown.index(front):
            return 0.0
        return self.rect(id).overlap(self.rect(front.id))

    def attention(self, id: str, hovered: str = "") -> str:
        """low / medium / high, resolved: the person's choice, else the guide's step, else the
        rule (mostly covered by the front floating surface: low; the pointer over it brings it
        back to medium)."""
        s = self.surface(id)
        if s.attention in ATTENTION:
            return s.attention
        if self.guide is not None:
            return "high" if id in self.guide else "medium" if id in self.guide_active else "low"
        if self.covered(id) > COVERED and id != hovered:
            return "low"
        return "medium"

    def intent(self, id: str, hovered: str = "") -> dict[str, Any]:
        """What is meant for one surface, in closed words only (the hand-shake with the
        presentation side): placement, area, attention, its sections' folds, family, font,
        density and motion. No colour, scheme or tone: ``design`` adds those."""
        s = self.surface(id)
        return {
            "placement": s.placement,
            "area": s.area,
            "attention": self.attention(id, hovered),
            "folds": {x: self.sections[x].fold for x in s.sections()},
            "family": s.family,
            "font": self.font(id),
            "density": self.look["density"],
            "motion": self.look["motion"],
        }

    def emphasis(self, item: str, related: frozenset[str] | set[str] | tuple = ()) -> str:
        """An item's emphasis: the subject, related to it, faded (there is a subject and the
        item is neither) or plain (there is no subject)."""
        if not self.subject:
            return "plain"
        if item == self.subject:
            return "subject"
        return "related" if item in related else "faded"

    # ---- what the wheel, the keys and a drag mean ------------------------------------------------
    def wheel(self, turn: float, x: float, y: float) -> dict[str, Any]:
        """Turned with the zoom's keys at a point of the window (shares of it): the desk's zoom."""
        k = ZOOM_STEP if turn > 0 else 1 / ZOOM_STEP
        return {"op": "zoom", "value": self.view["zoom"] * k, "at_x": x, "at_y": y}

    def wheel_pans(self, dx: float, dy: float, sideways: bool = False) -> dict[str, Any]:
        """Turned on the empty desk (in a wheel's own units, 120 a notch): the desk moves."""
        if sideways:
            dx, dy = dy, 0
        k = WHEEL_PAN / 120 / self.view["zoom"]
        return {"op": "pan", "x": self.view["x"] - dx * k, "y": self.view["y"] - dy * k}

    def let_go_at(self, id: str, x: float, y: float) -> dict[str, Any]:
        """A panel dragged to a place of the desk and let go: at 100% it stays on the screen,
        zoomed it may be anywhere near the home area."""
        if self.at_home():
            w = min(self.rect(id).w, 1)
            x, y = min(max(0.0, x), 1 - w * 0.3), min(max(0.0, y), 0.95)
        else:
            x, y = min(max(-3.0, x), 4.0), min(max(-3.0, y), 4.0)
        return {"op": "move", "surface": id, "x": round(x, 4), "y": round(y, 4)}

    # ---- ops ------------------------------------------------------------------------------------
    def apply(self, op: dict[str, Any]) -> None:
        """One change, by name: ``{"op": "shrink", "surface": "lenses"}``; logged. ``by`` says
        who it is by (``{"op": ..., "by": "agent"}``): the hand unless said."""
        name = op.get("op")
        fn = getattr(self, f"op_{name}", None)
        if not isinstance(name, str) or fn is None:
            raise LayoutError(f"no op {name!r} (ops: {', '.join(OPS)})")
        by = op.get("by", W.HAND)
        if by not in W.SET_BY:
            raise LayoutError(f"by is one of {', '.join(W.SET_BY)}")
        given = {k: v for k, v in op.items() if k not in ("op", "by")}
        said = self._refusal(name, op, by)
        try:
            if said is not None:  # tried on a copy: saying again what is so is let through
                tried = deepcopy(self)
                getattr(tried, f"op_{name}")(**given)
                if tried._stood() != self._stood():
                    raise Refused(said, op, self.called(said.target))
                self.log.append(dict(op))
                return
            fn(**given)
        except TypeError as exc:
            raise LayoutError(f"{name}: {exc}") from None
        self.log.append(dict(op))
        if name == "standard":
            self.by.clear()  # everything is as registered again
        for arg, term in SETS.get(name, ()):
            self.by[str(op[arg]), term] = by
        if name == "attention" and op["level"] == "auto":  # the default asked for: nobody's
            self.by.pop((str(op["surface"]), W.ATTENDING), None)

    def _refusal(self, name: str, op: dict[str, Any], by: str) -> Said | None:
        """What is said if ``by`` may not make this change: who set one of the things it sets."""
        if by == W.HAND:
            return None
        if name == "standard":  # everything back as registered
            things = [*self.by, *((s.id, W.ATTENDING) for s in self.surfaces)]
        else:
            things = [(str(op[arg]), t) for arg, t in SETS.get(name, ()) if arg in op]
        for thing, term in things:
            holder = self.by.get((thing, term), "")
            if not holder and term == W.ATTENDING and self._chosen(thing):
                holder = W.HAND  # a choice kept from an earlier run is the person's
            if holder and (why := refusal(left_by("", holder, W.ASKED_AGAIN), by)):
                return Said(W.REFUSED, thing, why, Verb(name, thing))
        return None

    def _chosen(self, id: str) -> bool:
        return any(s.id == id and s.attention in ATTENTION for s in self.surfaces)

    def _stood(self) -> dict[str, Any]:
        """All an op can change, but not who set it."""
        return {k: v for k, v in vars(self).items() if k not in ("by", "log")}

    def called(self, thing: str) -> str:
        """What the person calls a surface, a section or an area."""
        for s in self.surfaces:
            if s.id == thing:
                return s.title or thing
        if thing in self.sections:
            return self.sections[thing].title or thing
        return f"the {thing} side" if thing in AREAS else thing

    def replay(self, ops: list[dict[str, Any]]) -> None:
        for op in ops:
            self.apply(op)

    def op_show(self, surface: str) -> None:
        self.surface(surface).shown = True
        s = self.surface(surface)
        if s.placement != "docked":
            self._to_front(s)

    def op_hide(self, surface: str) -> None:
        self.surface(surface).shown = False

    def op_dock(self, surface: str, area: str = "", before: str = "") -> None:
        """Docked: where it was last, or in ``area`` (left, right or bottom), before the surface
        ``before`` that is docked there, else last."""
        s = self.surface(surface)
        if s.made:
            raise LayoutError(f"{surface} was torn out: it has no dock (bring its sections home)")
        if area:
            if area not in SIDES:
                raise LayoutError(f"a panel docks at {', '.join(SIDES)}")
            if s.home_area not in SIDES:
                raise LayoutError(f"{surface} keeps the {s.home_area}")
            if before and (before == surface or before not in self.beside(area)):
                raise LayoutError(f"{before} is not docked at the {area}")
            self._dock_at(s, area, before)
        elif before:
            raise LayoutError("before needs an area")
        s.placement, s.shown = "docked", True
        self._to_back(s)

    def _dock_at(self, s: Surface, area: str, before: str) -> None:
        others = [k for k in self.beside(area) if k != s.id]
        if others:  # a fair share beside those that are there, whatever they have
            s.weight = sum(self.surface(k).weight for k in others) / len(others)
        s.area, s.placement, s.shown = area, "docked", True
        self.stand.remove(s.id)
        at = self.stand.index(before) if before else len(self.stand)
        self.stand.insert(at, s.id)

    def op_split(self, surface: str, after: str, share: float) -> None:
        """Two neighbours in one area: ``surface`` gets ``share`` (0 to 1) of their room, ``after``
        the rest (the line between them dragged)."""
        a, b = self.surface(surface), self.surface(after)
        some = self.beside(a.area)
        if surface not in some or some[some.index(surface) + 1 :][:1] != [after]:
            raise LayoutError(f"{surface} and {after} are not docked one after the other")
        both = a.weight + b.weight
        a.weight = both * min(1 - SPLIT_LEAST, max(SPLIT_LEAST, float(share)))
        b.weight = both - a.weight

    def op_float(self, surface: str) -> None:
        s = self.surface(surface)
        if s.rect is None:
            s.rect = self._first_float(s)
        s.placement, s.shown = "floating", True
        self._to_front(s)

    def op_shrink(self, surface: str) -> None:
        self.op_float(surface)
        self.surface(surface).placement = "shrunk"

    def op_grow(self, surface: str) -> None:
        self.op_float(surface)

    def op_move(self, surface: str, x: float, y: float) -> None:
        """The drawn top-left to (x, y); docked, it floats first."""
        s = self.surface(surface)
        if s.placement == "docked":
            self.op_float(surface)
        r = self.rect(surface)
        full = s.rect or self._first_float(s)
        s.rect = full.at(full.x + (float(x) - r.x), full.y + (float(y) - r.y))
        self._to_front(s)

    def op_size(self, surface: str, w: float, h: float) -> None:
        """A new drawn size; shrunk, the full size is worked back so growing keeps the share."""
        s = self.surface(surface)
        if s.placement == "docked":
            self.op_float(surface)
        full = s.rect or self._first_float(s)
        w, h = float(w), float(h)
        if s.placement == "shrunk":
            w, h = w / s.shrink[0], h / s.shrink[1]
        s.rect = Rect(full.x, full.y, max(w, 0.05), max(h, 0.04))

    def op_raise(self, surface: str) -> None:
        s = self.surface(surface)
        if s.placement != "docked":
            self._to_front(s)

    def op_area(self, area: str, size: float) -> None:
        """An area's share of the desk (its edge dragged)."""
        if area not in self.sizes:
            raise LayoutError(f"area is one of {', '.join(self.sizes)}")
        self.sizes[area] = round(min(AREA_MOST, max(AREA_LEAST, float(size))), 4)

    def op_fold(self, section: str) -> None:
        self._section(section).fold = "folded"

    def op_unfold(self, section: str) -> None:
        self._section(section).fold = "open"

    def op_tear(self, section: str, x: float | None = None, y: float | None = None) -> None:
        """The section out into a surface of its own, near where it was."""
        src, c, _ = self.where(section)
        r = self.rect(src.id)
        w = max(0.16, r.w / max(1, len(src.columns)))
        h = min(0.45, max(0.18, r.h / max(1, len(src.columns[c]))))
        x = min(max(0.0, r.x - w * 0.6), 1 - w) if x is None else float(x)
        y = min(r.y + 0.08, 1 - h) if y is None else float(y)
        new = Surface(f"{section}~", self.sections[section].title, src.area, placement="floating",
                      rect=Rect(x, y, w, h), made=True, options=dict(src.options),
                      family=src.family)  # fmt: skip
        k = 2
        while any(s.id == new.id for s in self.surfaces):
            new.id = f"{section}~{k}"
            k += 1
        self._take(section)
        new.columns = [[section]]
        self.sections[section].fold = "open"
        self.surfaces.append(new)

    def op_put(
        self, section: str, surface: str, column: int = 0, row: int | None = None,
        beside: bool = False,
    ) -> None:  # fmt: skip
        """Into another surface: ``beside``, a new column at ``column``; else into column
        ``column`` at ``row``."""
        target = self.surface(surface)
        self._section(section)
        cols = target.columns
        if not beside and section in target.sections() and len(cols[column]) == 1:
            return
        self._take(section, keep=target)
        cols = target.columns
        if beside or not cols:
            cols.insert(max(0, min(int(column), len(cols))), [section])
        else:
            col = cols[max(0, min(int(column), len(cols) - 1))]
            col.insert(len(col) if row is None else max(0, min(int(row), len(col))), section)
        self.sections[section].fold = "open"  # moved to be seen
        target.shown = True
        self._tidy()

    def op_home(self, section: str) -> None:
        sec = self._section(section)
        home = self.surface(sec.home)
        if not home.sections():  # it was hidden for want of sections: it shows again
            home.shown = True
        self._take(section, keep=home)
        for c, std in enumerate(home.standard):
            if section in std:
                while len(home.columns) <= c:
                    home.columns.append([])
                col = home.columns[c]
                before = [s for s in std[: std.index(section)] if s in col]
                col.insert(col.index(before[-1]) + 1 if before else 0, section)
        self._tidy()

    def op_standard(self) -> None:
        """Everything back as registered: docked, at home, open, shown as at the start, the
        areas their first size, the view at 100%."""
        for sid in list(self.sections):
            if self.away(sid):
                self.op_home(sid)
            self.sections[sid].fold = "open"
        for s in self.surfaces:
            s.placement, s.rect = s.standard_placement, None
            s.area, s.weight = s.home_area or s.area, 1.0
            s.columns = [list(c) for c in s.standard]
            s.shown = s.standard_shown
        self.surfaces.sort(key=lambda s: self._registered(s.id))
        self.stand = list(self.order)
        self.sizes = dict(AREA_SIZES)
        self.view = dict(HOME_VIEW)

    def op_font(self, surface: str, scale: float) -> None:
        """The surface's text size, as a share of the base size (1.0)."""
        self.surface(surface).options["font"] = round(
            min(FONT_MOST, max(FONT_LEAST, float(scale))), 3
        )

    def font(self, surface: str) -> float:
        return float(self.surface(surface).options.get("font", 1.0))

    def font_step(self, surface: str, steps: int) -> dict[str, Any]:
        """The op for ``steps`` clicks of [+] (or [-]) from the size now."""
        scale = round(self.font(surface) * FONT_STEP**steps, 3)
        return {"op": "font", "surface": surface, "scale": scale}

    def op_text(self, scale: float = 1.0) -> None:
        """The text size of everything around the graph (1.0: the usual). The zoom is apart."""
        self.text = round(min(TEXT_MOST, max(TEXT_LEAST, float(scale))), 3)

    def text_step(self, steps: int) -> dict[str, Any]:
        """The op for ``steps`` clicks of [+] (or [-]): whole tens of a percent."""
        return {"op": "text", "scale": (round(self.text * 10) + steps) / 10}

    def op_pref(self, key: str, value: Any) -> None:
        """A section's own choice (``"console.wrap": False``); the same wherever it sits."""
        self.prefs[str(key)] = value

    def op_attention(self, surface: str, level: str) -> None:
        if level not in ("auto", *ATTENTION):
            raise LayoutError(f"attention is auto, {', '.join(ATTENTION)}")
        self.surface(surface).attention = level

    def op_guide_focus(self, surfaces: list[str], active: list[str] | None = None) -> None:
        """A guide's step: ``surfaces`` high (the focus), ``active`` medium (in the talk), the
        rest low (the person's own choices still win)."""
        for sid in [*surfaces, *(active or [])]:
            self.surface(sid)
        self.guide = list(surfaces)
        self.guide_active = [x for x in (active or []) if x not in surfaces]

    def op_guide_clear(self) -> None:
        self.guide, self.guide_active = None, []

    def op_density(self, value: str) -> None:
        self._look("density", value)

    def op_motion(self, value: str) -> None:
        self._look("motion", value)

    def op_scheme(self, value: str) -> None:
        self._theme("scheme", value)

    def op_tone(self, value: str) -> None:
        self._theme("tone", value)

    def op_subject(self, item: str) -> None:
        """The item every panel marks as the subject ("" clears it)."""
        self.subject = str(item)

    # ---- the desk view: zoom and pan ------------------------------------------------------------
    def to_screen(self, r: Rect) -> Rect:
        """A desk rect as fractions of the view."""
        v = self.view
        z = v["zoom"]
        return Rect((r.x - v["x"]) * z, (r.y - v["y"]) * z, r.w * z, r.h * z)

    def to_desk(self, sx: float, sy: float) -> tuple[float, float]:
        """A point in view fractions as a desk point."""
        v = self.view
        return sx / v["zoom"] + v["x"], sy / v["zoom"] + v["y"]

    def at_home(self) -> bool:
        return self.view == HOME_VIEW

    def op_zoom(self, value: float, at_x: float = 0.5, at_y: float = 0.5) -> None:
        """Zoom to ``value``, keeping the desk point under (at_x, at_y) (view fractions)."""
        z = _zoom(value)
        dx, dy = self.to_desk(float(at_x), float(at_y))
        self.view = {"zoom": z, "x": round(dx - at_x / z, 4), "y": round(dy - at_y / z, 4)}

    def op_pan(self, x: float, y: float) -> None:
        """The desk point (fractions) to show at the view's top-left."""
        self.view = {**self.view, "x": round(float(x), 4), "y": round(float(y), 4)}

    def op_view(self, zoom: float = 1.0, x: float = 0.0, y: float = 0.0) -> None:
        self.view = {"zoom": _zoom(zoom), "x": round(float(x), 4), "y": round(float(y), 4)}

    def op_fit(self, surfaces: list[str] | None = None, margin: float = 0.03) -> None:
        """Zoom and pan so these surfaces (default: every shown one, and the home area) are in
        view, never past 100%."""
        ids = surfaces or self.visible()
        rs = [self.rect(i) for i in ids]
        if not surfaces:
            rs.append(Rect(0, 0, 1, 1))
        x0, y0 = min(r.x for r in rs), min(r.y for r in rs)
        x1, y1 = max(r.x + r.w for r in rs), max(r.y + r.h for r in rs)
        w, h = (x1 - x0) + 2 * margin, (y1 - y0) + 2 * margin
        z = min(1.0, 1 / w, 1 / h)
        self.op_view(z, (x0 + x1) / 2 - 0.5 / z, (y0 + y1) / 2 - 0.5 / z)

    # ---- keeping --------------------------------------------------------------------------------
    def to_json(self) -> dict[str, Any]:
        """What lasts from one run to the next (a guide's step does not: it ends with the
        guide)."""
        return {
            "surfaces": [_surface_json(s) for s in self.surfaces],
            "folds": {k: s.fold for k, s in self.sections.items()},
            "prefs": dict(self.prefs),
            "sizes": dict(self.sizes),
            "stand": list(self.stand),
            "look": dict(self.look),
            "theme": dict(self.theme),
            "text": self.text,
            "style": STYLE,
            "subject": self.subject,
            "view": dict(self.view),
        }

    def restore(self, data: dict[str, Any] | None) -> bool:
        """Take a kept layout if it places exactly the sections registered (anything else: the
        standard one stays). The window's shape (titles, areas, homes) comes from registering."""
        if not isinstance(data, dict):
            return False
        try:
            own = {s.id: s for s in self.surfaces}
            surfaces = []
            for x in data["surfaces"]:
                x = dict(x)
                x["rect"] = Rect(**x["rect"]) if x.get("rect") else None
                s = own.get(x["id"])
                if s is not None:
                    keep = {k: getattr(s, k) for k in _SHAPE}
                    if "stand" not in data:  # kept before a panel could dock elsewhere
                        x["area"] = s.area
                    s2 = Surface(**{**asdict(s), **x, **keep})
                    if s2.area not in SIDES or s.home_area not in SIDES:
                        s2.area = s.area
                    s2.weight = max(float(s2.weight), 0.01)
                    s2.rect = x["rect"]
                elif x.get("made"):
                    x["shrink"] = tuple(x.get("shrink", (0.8, 0.75)))
                    x.pop("float_at", None)
                    s2 = Surface(**x)
                else:
                    continue
                if s2.placement not in PLACEMENTS:
                    s2.placement = "docked"
                surfaces.append(s2)
            placed = sorted(sec for s in surfaces for sec in s.sections())
            if placed != sorted(self.sections) or set(own) - {s.id for s in surfaces}:
                return False
        except (KeyError, TypeError, ValueError):
            return False
        self.surfaces = surfaces
        self.by.clear()  # who set what is not kept
        stand = [k for k in data.get("stand") or [] if k in own]
        self.stand = list(dict.fromkeys(stand + self.order))
        for k, f in (data.get("folds") or {}).items():
            if k in self.sections and f in FOLDS:
                self.sections[k].fold = f
        self.prefs.update(data.get("prefs") or {})
        for k, v in (data.get("sizes") or {}).items():
            if k in self.sizes and isinstance(v, int | float):
                self.sizes[k] = min(AREA_MOST, max(AREA_LEAST, float(v)))
        for k, v in (data.get("look") or {}).items():
            if k in LOOK and v in LOOK[k]:
                self.look[k] = v
        # a layout kept before 2026-12-19 has scheme and tone in its look
        theme = {**(data.get("look") or {}), **(data.get("theme") or {})}
        if data.get("style") != STYLE:  # kept before one shade became the usual look
            theme.pop("tone", None)
        for k, v in theme.items():
            if k in THEME and v in THEME[k]:
                self.theme[k] = v
        if isinstance(data.get("text"), int | float):
            self.op_text(data["text"])
        self.subject = str(data.get("subject") or "")
        v = data.get("view") or {}
        if all(isinstance(v.get(k), int | float) for k in ("zoom", "x", "y")):
            self.op_view(v["zoom"], v["x"], v["y"])
        return True

    def layouts(self) -> dict[str, Layout]:
        """The sections as MWidget items: each surface's own sections in order, those moved in
        as ``<home>/<section>``, and ``away`` for those sent elsewhere (``mwidget.layout``)."""
        out = {s.id: Layout(order=[], away={}) for s in self.surfaces}
        for s in self.surfaces:
            for sec in s.sections():
                home = self.sections[sec].home
                out[s.id].order.append(sec if home == s.id else f"{home}/{sec}")
                if home != s.id and home in out:
                    out[home].away[sec] = s.id
        return out

    # ---- helpers --------------------------------------------------------------------------------
    def _registered(self, id: str) -> int:
        return self.order.index(id) if id in self.order else len(self.order)

    def _stands(self, id: str) -> int:
        return self.stand.index(id) if id in self.stand else len(self.stand)

    def _docked_in(self, area: str):
        return (s for s in self.surfaces if s.shown and s.placement == "docked" and s.area == area)

    def _first_float(self, s: Surface) -> Rect:
        if s.float_at is None:
            return self.home_rect(s.id) if not s.made else Rect(0.3, 0.2, 0.3, 0.4)
        anchor, w, h = s.float_at
        c = self.centre()
        w, h = c.w * w, c.h * h
        x = c.x + 0.01 if "left" in anchor else c.x + c.w - w - 0.01
        y = c.y + 0.01 if anchor.startswith("top") else c.y + c.h - h - 0.01
        if anchor == "top-centre":
            x = c.x + (c.w - w) / 2
        return Rect(round(x, 4), round(y, 4), round(w, 4), round(h, 4))

    def _section(self, section: str) -> Section:
        if section not in self.sections:
            raise LayoutError(f"no section {section!r}")
        return self.sections[section]

    def _look(self, key: str, value: str) -> None:
        if value not in LOOK[key]:
            raise LayoutError(f"{key} is one of {', '.join(LOOK[key])}")
        self.look[key] = value

    def _theme(self, key: str, value: str) -> None:
        if value not in THEME[key]:
            raise LayoutError(f"{key} is one of {', '.join(THEME[key])}")
        self.theme[key] = value

    def _take(self, section: str, keep: Surface | None = None) -> None:
        s, c, r = self.where(section)
        del s.columns[c][r]
        self._tidy(keep)

    def _tidy(self, keep: Surface | None = None) -> None:
        """A made surface left empty goes; a registered one is hidden (its sections are all
        away) until one comes home."""
        for s in list(self.surfaces):
            s.columns = [c for c in s.columns if c]
            if s.made and not s.columns and s is not keep:
                self.surfaces.remove(s)
            elif not s.made and not s.columns and s is not keep:
                s.shown = False

    def _to_front(self, s: Surface) -> None:
        self.surfaces.remove(s)
        self.surfaces.append(s)

    def _to_back(self, s: Surface) -> None:
        self.surfaces.remove(s)
        self.surfaces.insert(0, s)


def _implied(s: Surface) -> Description:
    """What registering a surface implies, in a description's words: it is shown or not and can
    be shrunk; it docks at its side and floats; it takes the desk's ops. A surface torn out of
    another only floats. Nothing today says whether one works in it, or which events it tells of."""
    if s.made:
        stands: tuple[str, ...] = (W.FLOATING,)
    elif s.standard_placement == "floating":
        stands = (W.FLOATING, W.DOCKED)
    else:
        stands = (W.DOCKED, W.FLOATING)
    return described(
        "panel",
        starts=W.OPEN if s.standard_shown else W.HIDDEN,
        stands=stands,
        at=s.home_area or s.area,
        least=(0, least_lines(s.id) or 0),
    )


_SHAPE = (
    "title", "home_area", "standard", "shrink", "anchor", "float_at", "family", "standard_shown",
    "standard_placement",
)  # fmt: skip
OPS = sorted(n[3:] for n in dir(Desk) if n.startswith("op_"))


def _zoom(value: float) -> float:
    return round(min(ZOOM_MOST, max(ZOOM_LEAST, float(value))), 4)


def _surface_json(s: Surface) -> dict[str, Any]:
    d = asdict(s)
    d.pop("standard", None)
    return d


def state(desk: Desk, hovered: str = "") -> dict[str, Any]:
    """What a guide or an agent reads: each shown surface's placement, attention, rect (desk
    fractions) and sections, the view, the look, the theme and the ops there are."""
    return {
        "surfaces": [
            {
                "id": s.id,
                "title": s.title,
                "shown": s.shown,
                "placement": s.placement,
                "area": s.area,
                "attention": desk.attention(s.id, hovered),
                "rect": {k: round(v, 3) for k, v in asdict(desk.rect(s.id)).items()},
                "sections": [
                    {"id": x, "title": desk.sections[x].title, "fold": desk.sections[x].fold}
                    for x in s.sections()
                ],
            }
            for s in desk.surfaces
        ],
        "view": dict(desk.view),
        "look": dict(desk.look),
        "theme": dict(desk.theme),
        "guide": desk.guide,
        "ops": OPS,
    }
