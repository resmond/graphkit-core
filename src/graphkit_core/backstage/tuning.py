"""Tunings: one checked change to the view's state, by path (D32).

The state a backstage window tunes is ``Backstage``: the perspective in use (its dict form, as
``to_dict`` gives it; None without one) and the view's settings (``ViewSettings``). A value is
named by a path:

    pose.gap                    a perspective's value
    rules[3].opacity            a rule's channel (rules counted from 0, node and edge alike)
    selection.args.members      a named query's argument
    view.steps.move             a view setting
    walk.steps[1].relationship  a walk's step (D35); ``walk`` alone starts or ends a walk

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
from dataclasses import dataclass, field, replace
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
    SWITCHES,
    SettingsError,
    ViewSettings,
    parse_settings,
)
from graphkit_core.schema import Schema, WalkError, parse_walk, ring_labels, step_options
from graphkit_core.schema.walk import DIRECTIONS as WALK_DIRECTIONS
from graphkit_core.schema.walk import MAX as WALK_MAX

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
    """What a backstage window shows and tunes. ``walk``: the walk in use (dict form, D35), its
    results shown in the plain view; ``schema``: the source's, to offer and check steps."""

    perspective: Mapping[str, Any] | None = None  # dict form; None: no perspective in use
    settings: ViewSettings = field(default_factory=ViewSettings)
    walk: Mapping[str, Any] | None = None
    schema: Schema | None = field(default=None, compare=False)
    templates: tuple[Any, ...] = field(default=(), compare=False)  # WalkTemplates that fit (D35)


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
    def slider(self) -> bool:
        """Whether a slider helps: a measure with a range (spacing, gap, scale, opacity, yaw).
        A whole number (a count, a limit, a weight, milliseconds) is typed or stepped."""
        return self.kind == "number" and self.lo is not None and self.hi is not None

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
    if parts[0] == "walk":
        return _get(state.walk, parts[1:]) if state.walk is not None else None
    return _get(state.perspective, parts) if state.perspective is not None else None


# ---- tuning -----------------------------------------------------------------------------
def tune(state: Backstage, path: str, value: Any) -> tuple[Backstage, Tuning]:
    """``state`` with the value at ``path`` set, checked whole; raises TuningError saying
    what is allowed there."""
    parts = split(path)
    before = value_at(state, path)
    if parts[0] == "walk":
        walk = _tune_walk(state, parts, value)
        at = datetime.now(UTC).isoformat(timespec="seconds")
        new = replace(state, walk=walk)
        return new, Tuning(path, _plain(before), _plain(value), None, at)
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
        new, name = replace(state, settings=settings), None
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
        new, name = replace(state, perspective=data), data.get("name")
    at = datetime.now(UTC).isoformat(timespec="seconds")
    return new, Tuning(path, _plain(before), _plain(value), name, at)


def _tune_walk(state: Backstage, parts: list[str | int], value: Any) -> Mapping[str, Any] | None:
    """The walk with one value set (or taken away), checked against the schema. A step whose
    relationship changes gets a direction and a kept label that fit it, and later steps that no
    longer fit are dropped, so changing a step never leaves the walk refused."""
    if len(parts) == 1:  # the whole walk: start one, or end it
        if value is None:
            return None
        data: Any = _plain(value)
    else:
        if state.walk is None:
            raise TuningError("walk: no walk in use")
        data = copy.deepcopy(_plain(state.walk))
        if parts[-1] == "keep" and value == ANY_LABEL:
            value = ""
        try:
            if value is None:
                holder = _get(data, parts[1:-1])
                if not isinstance(holder, dict) or parts[-1] not in holder:
                    raise KeyError(parts)
                del holder[parts[-1]]
            else:
                _set(data, parts[1:], value)
        except (KeyError, IndexError, TypeError):
            raise TuningError(f"{join(parts)}: not in this walk") from None
        if len(parts) >= 4 and parts[1] == "steps" and isinstance(parts[2], int):
            _fit_step(data, parts[2], state.schema, changed=str(parts[3]))
    for _ in range(len(data.get("steps") or []) + 1):
        try:
            return parse_walk(data, state.schema).to_dict()
        except WalkError as exc:
            k = _step_of(str(exc))
            edited = parts[2] if len(parts) >= 3 and isinstance(parts[2], int) else -1
            if k is None or k <= edited or len(parts) == 1:
                raise TuningError(f"walk.{exc}") from None
            data["steps"] = data["steps"][:k]  # a later step no longer fits: drop it
    raise TuningError("walk: cannot be made to fit the schema")


ANY_LABEL = "any"  # a step's keep: no label kept apart


def _step_of(message: str) -> int | None:
    m = re.match(r"steps\[(\d+)\]", message)
    return int(m.group(1)) if m else None


def _fit_step(data: dict, k: int, schema: Schema | None, changed: str) -> None:
    """After step ``k``'s relationship changed: a direction it goes, and no kept label it does
    not reach."""
    if schema is None or changed != "relationship":
        return
    steps = data.get("steps") or []
    step = steps[k]
    try:
        before = parse_walk({**data, "steps": steps[:k]}, schema)
    except WalkError:
        return
    ways = [o for o in step_options(before, schema) if o.relationship == step["relationship"]]
    if not ways:
        return
    if step.get("direction", "out") not in ("both", *(o.direction for o in ways)):
        step["direction"] = ways[0].direction
    way = step.get("direction", "out")
    reached = {t for o in ways if way in ("both", o.direction) for t in o.targets}
    if step.get("keep") and step["keep"] not in reached:
        step["keep"] = ""


def join(parts: list[str | int]) -> str:
    out = ""
    for p in parts:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else p)
    return out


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


def _setting_fields(state: Backstage, section: str) -> list[Field]:
    """A section of the view's settings: a switch is a yes or no, the others have a range."""
    out = []
    for key, v in state.settings.to_dict()[section].items():
        path, text = f"view.{section}.{key}", HELP[section, key]
        if (section, key) in SWITCHES:
            out.append(Field(path, key, "bool", v, help=text))
        else:
            out.append(_num(path, key, v, *RANGES[section, key], text))
    return out


def fields(state: Backstage, part: str) -> list[Field]:
    """What the part ``part`` of the backstage graph (a node id of ``backstage_graph``) offers
    to tune, with the values in effect."""
    p = state.perspective or {}
    out: list[Field] = []
    if part == "walk:focus" and state.walk is not None:
        return _focus_fields(state)
    if part.startswith("walk:step:") and state.walk is not None:
        return _step_fields(state, int(part.rsplit(":", 1)[1]))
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
        out += _setting_fields(state, part.split(":", 1)[1])
    return out


def _focus_fields(state: Backstage) -> list[Field]:
    """The focus: its label, the property values its nodes must have (and the properties that
    could be added), how many nodes it takes."""
    f = state.walk.get("focus") or {}
    schema = state.schema
    out: list[Field] = []
    if f.get("ids"):
        out.append(Field("walk.focus.ids", "nodes", "list", list(f["ids"])))
    if schema is not None and (f.get("label") or not f.get("ids")):
        names = [x.label for x in sorted(schema.labels, key=lambda x: (-x.count, x.label))]
        out.append(_choice("walk.focus.label", "label", f.get("label", ""), names))
    elif f.get("label"):
        out.append(Field("walk.focus.label", "label", "text", f["label"]))
    where = f.get("where") or {}
    for k, v in where.items():
        out.append(_arg(f"walk.focus.where.{k}", k, v))
    stats = schema.label(f.get("label", "")) if schema is not None else None
    if stats is not None:
        order = {"identifier": 0, "categorical": 1, "varied": 2}
        props = sorted(
            (x for x in stats.properties if x.kind in order and x.name not in where),
            key=lambda x: (order[x.kind], x.name),
        )
        for x in props[:6]:
            out.append(
                Field(
                    f"walk.focus.where.{x.name}",
                    x.name,
                    "text",
                    "",
                    help=f"{x.kind}, {x.distinct:,} values",
                    set=False,
                )
            )
    out.append(_num("walk.focus.limit", "limit", f.get("limit", 10), 1, WALK_MAX, True))
    return out


def _step_fields(state: Backstage, k: int) -> list[Field]:
    """Step ``k``: its relationship (from those that leave the ring before), direction, the
    label it keeps, its cap; the relationship's help gives its fan-out."""
    steps = state.walk.get("steps") or []
    if not 0 <= k < len(steps):
        return []
    s = steps[k]
    schema = state.schema
    path = f"walk.steps[{k}]"
    out: list[Field] = []
    stats = step_stats(state, k)
    hint = fan_out_text(stats) if stats else ""
    if schema is not None:
        try:
            before = parse_walk({**state.walk, "steps": steps[:k]})
        except WalkError:
            before = None
        rels = (
            list(dict.fromkeys(o.relationship for o in step_options(before, schema)))
            if before
            else []
        )
        if s["relationship"] not in rels:
            rels.insert(0, s["relationship"])
        out.append(_choice(f"{path}.relationship", "relationship", s["relationship"], rels, hint))
    else:
        out.append(Field(f"{path}.relationship", "relationship", "text", s["relationship"]))
    out.append(
        _choice(f"{path}.direction", "direction", s.get("direction", "out"), WALK_DIRECTIONS)
    )
    reached = sorted(reach(state, k))
    keep = s.get("keep") or ANY_LABEL
    if reached or keep != ANY_LABEL:
        labels = [ANY_LABEL, *[x for x in reached if x != keep]]
        if keep != ANY_LABEL:
            labels.insert(1, keep)
        out.append(_choice(f"{path}.keep", "keep", keep, labels, "only nodes of this label"))
    out.append(_num(f"{path}.cap", "cap", s.get("cap", 50), 1, WALK_MAX, True, "nodes at most"))
    return out


def step_stats(state: Backstage, k: int):
    """The schema's numbers for step ``k`` (the busiest of the labels it leaves), or None."""
    schema, steps = state.schema, (state.walk or {}).get("steps") or []
    if schema is None or not 0 <= k < len(steps):
        return None
    try:
        before = parse_walk({**state.walk, "steps": steps[:k]})
    except WalkError:
        return None
    s = steps[k]
    way = s.get("direction", "out")
    found = [
        o
        for o in step_options(before, schema)
        if o.relationship == s["relationship"] and way in ("both", o.direction)
    ]
    return max(found, key=lambda o: o.fan_out.edges) if found else None


def reach(state: Backstage, k: int) -> set[str]:
    """The labels step ``k`` leads to, before any it keeps apart."""
    schema, steps = state.schema, (state.walk or {}).get("steps") or []
    if schema is None or not 0 <= k < len(steps):
        return set()
    try:
        w = parse_walk({**state.walk, "steps": [*steps[:k], {**steps[k], "keep": ""}]})
    except WalkError:
        return set()
    return ring_labels(w, schema)[-1]


def fan_out_text(stats) -> str:
    """``many; busiest huge (5,471)``: a step's cardinality class, and its busiest node's."""
    f = stats.fan_out
    if stats.worst == stats.typical:
        return f"{stats.typical} (at most {f.max:,})"
    return f"{stats.typical}; busiest {stats.worst} ({f.max:,})"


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
        out += _setting_fields(state, "layout")
    return out
