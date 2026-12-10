"""Tunings: one checked change to the view's state, by path (D32).

The state a backstage window tunes is ``Backstage``: the perspective in use (its dict form, as
``to_dict`` gives it; None without one) and the view's settings (``ViewSettings``). A value is
named by a path:

    pose.gap                    a perspective's value
    rules[3].opacity            a rule's channel (rules counted from 0, node and edge alike)
    selection.args.members      a named query's argument
    view.steps.move             a view setting

``fields(state, part)`` lists what a part of the backstage graph offers to tune, each with its
kind and range or choices, taken from the same limits the parsers enforce; ``tune`` sets one
value, checks the whole state again with those parsers and returns the new state with the
``Tuning`` (path, before, after) that a trail records. A control cannot make an invalid state.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from graphkit_core.perspective.arrange import AXES
from graphkit_core.perspective.camera import PROJECTIONS, VIEWPOINTS
from graphkit_core.perspective.compose import FACES
from graphkit_core.perspective.format import (
    DIRECTIONS,
    EMPHASES,
    FORMS,
    LINE_STYLES,
    PerspectiveError,
    parse,
)
from graphkit_core.perspective.palette import palette
from graphkit_core.perspective.settings import (
    HELP,
    RANGES,
    SettingsError,
    ViewSettings,
    parse_settings,
)

KINDS = ("number", "whole", "choice", "bool", "color", "text", "list")
# a rule's channels: kind and range, as format._check_channel holds them
CHANNELS: Mapping[str, tuple[str, float | None, float | None, tuple[str, ...]]] = {
    "form": ("choice", None, None, FORMS),
    "color": ("color", None, None, ()),
    "border_color": ("color", None, None, ()),
    "text_color": ("color", None, None, ()),
    "opacity": ("number", 0.0, 1.0, ()),
    "depth": ("number", 0.0, 1.0, ()),
    "desaturate": ("number", 0.0, 1.0, ()),
    "scale": ("number", 0.25, 2.0, ()),
    "style": ("choice", None, None, LINE_STYLES),
    "emphasis": ("choice", None, None, EMPHASES),
    "fields": ("list", None, None, ()),
}
# a rule's channels, in the order a card lists them, by the rule's kind
RULE_CHANNELS = {
    "node": (
        "form",
        "color",
        "border_color",
        "text_color",
        "emphasis",
        "opacity",
        "scale",
        "desaturate",
        "depth",
        "fields",
    ),
    "edge": ("color", "style", "opacity"),
}
# what a channel added to a rule starts at (a colour: the palette's first)
START = {
    "form": "card",
    "emphasis": "strong",
    "opacity": 1.0,
    "depth": 0.0,
    "desaturate": 0.0,
    "scale": 1.0,
    "style": "solid",
    "fields": [],
}


class TuningError(ValueError):
    pass


@dataclass(frozen=True)
class Backstage:
    """What a backstage window shows and tunes."""

    perspective: Mapping[str, Any] | None = None  # dict form; None: no perspective in use
    settings: ViewSettings = field(default_factory=ViewSettings)


@dataclass(frozen=True)
class Field:
    path: str
    label: str
    kind: str  # one of KINDS
    value: Any
    lo: float | None = None
    hi: float | None = None
    choices: tuple[str, ...] = ()
    help: str = ""
    set: bool = True  # False: a rule's channel it does not set yet (it can be added)

    @property
    def step(self) -> float:
        """A sensible step for a control: whole numbers 1, small ranges a hundredth."""
        if self.kind == "whole":
            return 1.0
        span = (self.hi or 1.0) - (self.lo or 0.0)
        return 0.01 if span <= 2 else 0.1 if span <= 20 else 1.0


@dataclass(frozen=True)
class Tuning:
    path: str
    before: Any
    after: Any
    perspective: str | None = None  # the perspective's name, when the path is in it
    at: str = ""  # ISO time, UTC

    def to_dict(self) -> dict[str, Any]:
        out = {"path": self.path, "before": self.before, "after": self.after, "at": self.at}
        if self.perspective:
            out["perspective"] = self.perspective
        return {k: v for k, v in out.items() if v is not None}


# ---- paths ------------------------------------------------------------------------------
_PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")
_PATH = re.compile(r"[^.\[\]]+(?:\.[^.\[\]]+|\[\d+\])*")


def split(path: str) -> list[str | int]:
    """``rules[3].opacity`` -> ["rules", 3, "opacity"]."""
    if not isinstance(path, str) or not _PATH.fullmatch(path):
        raise TuningError(f"{path}: not a path (e.g. pose.gap, rules[2].opacity)")
    return [m[1] if m[1] is not None else int(m[2]) for m in _PART.finditer(path)]


def _get(data: Any, parts: list[str | int]) -> Any:
    for p in parts:
        try:
            data = data[p]
        except (KeyError, IndexError, TypeError):
            return None
    return data


def _set(data: Any, parts: list[str | int], value: Any) -> None:
    for p in parts[:-1]:
        if isinstance(p, str) and isinstance(data, dict) and p not in data:
            data[p] = {}
        data = data[p]
    data[parts[-1]] = value


def value_at(state: Backstage, path: str) -> Any:
    parts = split(path)
    if parts[0] == "view":
        return _get(state.settings.to_dict(), parts[1:])
    return _get(state.perspective, parts) if state.perspective is not None else None


# ---- tuning -----------------------------------------------------------------------------
def tune(state: Backstage, path: str, value: Any) -> tuple[Backstage, Tuning]:
    """``state`` with the value at ``path`` set, checked whole; raises TuningError saying
    what is allowed there."""
    parts = split(path)
    before = value_at(state, path)
    if parts[0] == "view":
        data = state.settings.to_dict()
        if len(parts) == 2 and parts[1] in data and isinstance(value, Mapping):
            data[parts[1]] = {**data[parts[1]], **value}  # a section at once (a preset)
        elif len(parts) == 3:
            _set(data, parts[1:], value)
        else:
            raise TuningError(f"{path}: view.<section>.<key>")
        try:
            settings = parse_settings(data)
        except SettingsError as exc:
            raise TuningError(f"view.{exc}") from None
        new, name = Backstage(state.perspective, settings), None
    else:
        if state.perspective is None:
            raise TuningError(f"{path}: no perspective in use")
        data = copy.deepcopy(_plain(state.perspective))
        if parts == ["camera", "viewpoint"] and isinstance(data.get("camera"), dict):
            data["camera"].pop("yaw", None)  # a viewpoint replaces a turned camera
            data["camera"].pop("pitch", None)
        try:
            if value is None:  # take the value away (a rule's channel)
                holder = _get(data, parts[:-1])
                if not isinstance(holder, dict) or parts[-1] not in holder:
                    raise KeyError(path)
                del holder[parts[-1]]
            else:
                _set(data, parts, value)
        except (KeyError, IndexError, TypeError):
            raise TuningError(f"{path}: not in this perspective") from None
        try:
            parse(data)
        except PerspectiveError as exc:
            raise TuningError(str(exc)) from None
        new, name = Backstage(data, state.settings), data.get("name")
    at = datetime.now(UTC).isoformat(timespec="seconds")
    return new, Tuning(path, _plain(before), _plain(value), name, at)


def parse_input(f: Field, text: str) -> Any:
    """A value for ``f`` from what was typed (text, list and argument fields)."""
    text = text.strip()
    if f.kind == "list":
        if text.startswith("["):
            try:
                v = json.loads(text)
            except json.JSONDecodeError as exc:
                raise TuningError(f"{f.path}: {exc}") from None
            if isinstance(v, list):
                return v
        return [x.strip() for x in text.split(",") if x.strip()]
    if f.kind == "whole":
        try:
            return int(text)
        except ValueError:
            raise TuningError(f"{f.path}: a whole number") from None
    if f.kind == "number":
        try:
            return float(text)
        except ValueError:
            raise TuningError(f"{f.path}: a number") from None
    if f.kind == "bool":
        return text.lower() in ("1", "true", "yes", "on")
    return text


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


# ---- fields -----------------------------------------------------------------------------
def _num(path, label, value, lo, hi, whole=False, help="") -> Field:
    return Field(path, label, "whole" if whole else "number", value, lo, hi, (), help)


def _choice(path, label, value, choices, help="") -> Field:
    return Field(path, label, "choice", value, None, None, tuple(choices), help)


def _arg(path: str, key: str, value: Any) -> Field:
    if isinstance(value, bool):
        return Field(path, key, "bool", value)
    if isinstance(value, int):
        return _num(path, key, value, 0, 1_000_000, whole=True)
    if isinstance(value, float):
        return _num(path, key, value, -1e9, 1e9)
    if isinstance(value, list):
        return Field(path, key, "list", value)
    return Field(path, key, "text", value)


def fields(state: Backstage, part: str) -> list[Field]:
    """What the part ``part`` of the backstage graph (a node id of ``backstage_graph``) offers
    to tune, with the values in effect."""
    p = state.perspective or {}
    out: list[Field] = []
    if part == "stage:query":
        sel = p.get("selection") or {}
        for k, v in (sel.get("args") or {}).items():
            out.append(_arg(f"selection.args.{k}", k, v))
        if "lenses" in sel:
            out.append(
                _choice("selection.combine", "combine", sel.get("combine", "all"), ("all", "any"))
            )
    elif part == "stage:interest" and "interest" in p:
        i = p["interest"]
        out.append(_choice("interest.direction", "direction", i.get("direction"), DIRECTIONS))
        out.append(_num("interest.context", "context steps", i.get("context"), 0, 10, True))
    elif part.startswith("rule:"):
        k = int(part.split(":", 1)[1])
        rules = p.get("rules") or []
        if 0 <= k < len(rules):
            out += rule_fields(k, rules[k])
    elif part == "stage:shape":
        out += _shape_fields(state)
    elif part == "stage:camera" and "camera" in p:
        c = p["camera"]
        if "viewpoint" in c:
            out.append(_choice("camera.viewpoint", "viewpoint", c["viewpoint"], VIEWPOINTS))
        else:
            out.append(_num("camera.yaw", "yaw", c.get("yaw", 0.0), -360, 360))
            out.append(_num("camera.pitch", "pitch", c.get("pitch", 0.0), -90, 90))
        out.append(
            _choice(
                "camera.projection", "projection", c.get("projection", "orthographic"), PROJECTIONS
            )
        )
        out.append(Field("camera.fade_end_on", "fade end-on", "bool", c.get("fade_end_on", True)))
    elif part in ("stage:roll_out", "stage:steps"):
        section = part.split(":", 1)[1]
        values = state.settings.to_dict()[section]
        for key, v in values.items():
            lo, hi, whole = RANGES[section, key]
            out.append(_num(f"view.{section}.{key}", key, v, lo, hi, whole, HELP[section, key]))
    return out


def rule_fields(k: int, rule: Mapping[str, Any]) -> list[Field]:
    """A rule's channels: those it sets (``set``) and those it could (not ``set``, valued as
    they would start when added)."""
    kind = "edge" if "edge" in (rule.get("match") or {}) else "node"
    out = []
    for ch in RULE_CHANNELS[kind]:
        what, lo, hi, choices = CHANNELS[ch]
        if what == "color":
            choices = tuple(sw.name for sw in palette().swatches)
        on = ch in rule
        value = rule[ch] if on else START.get(ch, choices[0] if choices else None)
        label = ch.replace("_", " ")
        out.append(Field(f"rules[{k}].{ch}", label, what, value, lo, hi, choices, set=on))
    return out


def _shape_fields(state: Backstage) -> list[Field]:
    p = state.perspective or {}
    out: list[Field] = []
    if "pose" in p:
        pose = p["pose"]
        out.append(_choice("pose.face", "face", pose.get("face"), FACES))
        out.append(Field("pose.weight", "weight", "text", pose.get("weight")))
        for a in ("x", "y"):
            out.append(_num(f"pose.spacing.{a}", f"spacing {a}", pose["spacing"][a], 10, 5000))
        out.append(_num("pose.gap", "gap", pose.get("gap"), 20, 5000))
        out.append(_num("pose.stack", "stack", pose.get("stack"), 1, 100, True))
        for a in ("x", "y"):
            out.append(
                _num(
                    f"pose.clear.{a}",
                    f"clear {a}",
                    pose["clear"][a],
                    0,
                    5000,
                    help="space kept between drawn nodes",
                )
            )
    elif "nest" in p:
        nest = p["nest"]
        for a in ("x", "y"):
            out.append(_num(f"nest.spacing.{a}", f"spacing {a}", nest["spacing"][a], 10, 5000))
        out.append(_num("nest.pad", "pad", nest.get("pad"), 0, 500))
    elif "arrangement" in p:
        arr = p["arrangement"]
        out.append(_choice("arrangement.spread", "spread", arr.get("spread", "y"), AXES))
        out.append(_num("arrangement.rows", "rows", arr.get("rows", 8), 1, 1000, True))
    else:
        values = state.settings.to_dict()["layout"]
        for key, v in values.items():
            lo, hi, whole = RANGES["layout", key]
            out.append(_num(f"view.layout.{key}", key, v, lo, hi, whole, HELP["layout", key]))
    return out
