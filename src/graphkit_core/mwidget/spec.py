"""An MWidget's spec: what it holds, read from a YAML file (the code layer).

Its block ``describes`` says what the engine that arranges components reads about it
(``graphkit_core.components.describe``; D88). A spec without the block gets what today's code
implies for its shape (``implied``), and a block says only where the component differs. A block may
name the kind it differs from (``as: asked card``; ``mwidget.kinds``) in place of its shape's.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from graphkit_core.components.describe import DescribeError, Description, read
from graphkit_core.mwidget.kinds import COMPONENT_KINDS, described

# what pressing an item does, in the words the tools use for a call (``tools.EFFECTS``; spelt
# here, not imported: a test holds the two together). view: it only changes what is shown
EFFECTS = ("read", "view", "write", "run")
VIEW = "view"

SHAPES = ("card", "bar", "menu")  # a menu: a window's menu bar, holding commands and menus only
DIRECTIONS = ("row", "column")  # how a bar runs: along an edge (a row) or down one (a column)
# slider: a number from lo to hi; choice: one of choices (its index is the value); toggle: on or
# off; action: a button for a command the host offers; status: a text the host keeps up to date;
# part: a widget the host makes (the spec only places it)
KINDS = ("slider", "choice", "toggle", "action", "status", "part")
# what each shape can hold (an action may carry a menu of its own: a menu in the menu bar)
HOLDS = {"card": KINDS, "bar": KINDS, "menu": ("action", "toggle")}


class SpecError(ValueError):
    pass


def implied(shape: str, place: str = "") -> Description:
    """What today's code implies for a component of this shape, in a description's words: the
    kind of its name (``kinds``). Nothing here says which verbs a component takes or which events
    it tells of."""
    return described(shape, at=place)


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    kind: str
    tip: str = ""
    lo: float = 0
    hi: float = 0
    step: float = 1
    unit: str = ""
    choices: tuple[str, ...] = ()
    default: Any = None
    hidden: bool = False  # hidden until the person shows it (the code layer's own choice)
    # how an unfolding card draws it (D68, ``mwidget.unfolding``); a plain card ignores these
    section: str = ""  # drawn under its own section strip
    details: tuple[str, ...] = ()  # one line for each choice, shown under it
    labels: tuple[str, ...] = ()  # longer names for the choices, where a widget shows them
    only_when: tuple[
        tuple[str, str], ...
    ] = ()  # (key, choice) pairs: applies only while each holds
    look: str = ""  # a widget asked for by name ("ends": a switch with a dot at each end)
    level: int = 2  # the card's level from which it shows (2: open; 3: its next level)
    group: str = ""  # in a bar: neighbours of one group share a box
    # what pressing or setting it does, in the words the tools use (``tools.EFFECTS``: read,
    # view, write, run); "": not said, so it is the person's alone (D90)
    effect: str = ""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise SpecError(f"item {self.key!r}: kind {self.kind!r} is not one of {KINDS}")
        if self.effect and self.effect not in EFFECTS:
            raise SpecError(f"item {self.key!r}: effect {self.effect!r} is not one of {EFFECTS}")
        if self.kind == "choice" and not self.choices:
            raise SpecError(f"item {self.key!r}: a choice needs choices")
        for name, more in (("details", self.details), ("labels", self.labels)):
            if more and len(more) != len(self.choices):
                raise SpecError(f"item {self.key!r}: one of its {name} for each choice")
        if self.kind == "slider" and self.hi <= self.lo:
            raise SpecError(f"item {self.key!r}: a slider needs lo < hi")

    @property
    def others_may_press(self) -> bool:
        """A script or an agent may press it: it says that it only changes the view (the owner,
        2026-12-27). What saves, runs or does not say what it does is the person's to press."""
        return self.effect == VIEW

    def shown_value(self, value: Any) -> str:
        """The value in a few words, for a card's label."""
        v = self.default if value is None else value
        if v is None and self.kind == "choice":
            v = 0  # a choice with nothing chosen shows its first
        if v is None:
            return ""
        if self.kind == "choice":
            i = int(v)
            return self.choices[i] if 0 <= i < len(self.choices) else ""
        if self.kind == "slider":
            return f"{self.label.lower()} {float(v):g}{self.unit}"
        if self.kind == "toggle":
            return f"{self.label.lower()} {'on' if v else 'off'}"
        return str(v)


@dataclass(frozen=True)
class Spec:
    id: str
    title: str
    shape: str = "card"
    place: str = ""  # the slot it stands in: a corner for a card, a bar's name for a bar
    items: tuple[Item, ...] = ()
    summary: tuple[str, ...] = ()  # the items a card's label shows
    path: Path | None = field(default=None, compare=False)
    direction: str = "row"
    tears: bool = True  # an unfolding card's title pulled far enough tears it free (D68)
    # what the engine that arranges components reads (D88); None: what its shape implies
    describes: Description | None = None
    # for a panel: what its host is given at registering that a description has no word for
    # (``Desk.register``'s options, and the host's own)
    register: Mapping[str, Any] = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        if self.shape not in SHAPES:
            raise SpecError(f"{self.id}: shape {self.shape!r} is not one of {SHAPES}")
        if self.direction not in DIRECTIONS:
            raise SpecError(f"{self.id}: direction {self.direction!r} is not one of {DIRECTIONS}")
        keys = [i.key for i in self.items]
        if len(set(keys)) != len(keys):
            raise SpecError(f"{self.id}: an item key is used twice")
        cannot = [i.key for i in self.items if not self.accepts(i)]
        if cannot:
            raise SpecError(f"{self.id}: a {self.shape} cannot hold {cannot}")
        missing = [k for k in self.summary if k not in keys]
        if missing:
            raise SpecError(f"{self.id}: summary names no item {missing}")

    def accepts(self, item: Item) -> bool:
        """Whether an item of this kind can stand here (its own, or sent here)."""
        return item.kind in HOLDS[self.shape]

    @property
    def keys(self) -> list[str]:
        return [i.key for i in self.items]

    @property
    def description(self) -> Description:
        """What the engine reads about it: its ``describes`` block, else what its shape implies."""
        return self.describes or implied(self.shape, self.place)

    def item(self, key: str) -> Item:
        for i in self.items:
            if i.key == key:
                return i
        raise KeyError(key)

    def summary_text(self, values: dict[str, Any]) -> str:
        words = (self.item(k).shown_value(values.get(k)) for k in self.summary)
        return " · ".join(w for w in words if w)


def _item(raw: dict[str, Any], where: str) -> Item:
    if not isinstance(raw, dict) or "key" not in raw or "kind" not in raw:
        raise SpecError(f"{where}: each item needs a key and a kind")
    known = {
        "key",
        "label",
        "kind",
        "tip",
        "lo",
        "hi",
        "step",
        "unit",
        "choices",
        "default",
        "hidden",
        "section",
        "details",
        "labels",
        "only_when",
        "needs",  # the old name of only_when, still read
        "look",
        "level",
        "group",
        "effect",
    }
    unknown = set(raw) - known
    if unknown:
        raise SpecError(f"{where}: item {raw['key']!r} has unknown fields {sorted(unknown)}")
    return Item(
        key=str(raw["key"]),
        label=str(raw.get("label", raw["key"])),
        kind=str(raw["kind"]),
        tip=str(raw.get("tip", "")),
        lo=float(raw.get("lo", 0)),
        hi=float(raw.get("hi", 0)),
        step=float(raw.get("step", 1)),
        unit=str(raw.get("unit", "")),
        choices=tuple(str(c) for c in raw.get("choices", ())),
        default=raw.get("default"),
        hidden=bool(raw.get("hidden", False)),
        section=str(raw.get("section", "")),
        details=tuple(str(c) for c in raw.get("details", ())),
        labels=tuple(str(c) for c in raw.get("labels", ())),
        only_when=tuple(
            (str(k), str(v))
            for k, v in (raw.get("only_when") or raw.get("needs") or {}).items()  # needs: old name
        ),
        look=str(raw.get("look", "")),
        level=int(raw.get("level", 2)),
        group=str(raw.get("group", "")),
        effect=str(raw.get("effect", "")),
    )


def _describes(raw: Any, shape: str, place: str) -> Description:
    """A ``describes`` block over the kind it names (``as``), else over its shape's."""
    base = implied(shape, place) if shape in SHAPES else None
    if isinstance(raw, dict) and "as" in raw:
        if raw["as"] not in COMPONENT_KINDS:
            raise DescribeError(f"as: {raw['as']!r} is not one of {', '.join(COMPONENT_KINDS)}")
        base = described(raw["as"], **({"at": place} if place else {}))
        raw = {k: v for k, v in raw.items() if k != "as"}
    return read(raw, base)


def load_spec(path: str | Path) -> Spec:
    """Read one spec (YAML: id, title, shape, place, direction, items, summary, tears,
    describes, register)."""
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise SpecError(f"{path}: {exc}") from None
    if not isinstance(raw, dict) or "id" not in raw:
        raise SpecError(f"{path}: a spec needs an id")
    items = tuple(_item(r, str(path)) for r in raw.get("items") or ())
    shape, place = str(raw.get("shape", "card")), str(raw.get("place", ""))
    describes = None
    if "describes" in raw:
        try:
            describes = _describes(raw["describes"], shape, place)
        except DescribeError as exc:
            raise SpecError(f"{path}: describes: {exc}") from None
    register = raw.get("register") or {}
    if not isinstance(register, dict):
        raise SpecError(f"{path}: register: a block of options, each with its value")
    try:
        return Spec(
            id=str(raw["id"]),
            title=str(raw.get("title", raw["id"])),
            shape=shape,
            place=place,
            items=items,
            summary=tuple(str(k) for k in raw.get("summary") or ()),
            path=path,
            direction=str(raw.get("direction", "row")),
            tears=bool(raw.get("tears", True)),
            describes=describes,
            register={str(k): v for k, v in register.items()},
        )
    except SpecError as exc:
        raise SpecError(f"{path}: {exc}") from None


def load_specs(paths: Iterable[str | Path]) -> dict[str, Spec]:
    specs: dict[str, Spec] = {}
    for p in paths:
        s = load_spec(p)
        if s.id in specs:
            raise SpecError(f"{p}: id {s.id!r} is already used by {specs[s.id].path}")
        specs[s.id] = s
    return specs
