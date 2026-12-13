"""The perspective format: a TOML file (or the same as a dict), parsed and checked strictly.

    name = "mutators"
    description = "What changes the dependency graph, as cards"
    tags = ["dependency-graph"]

    [params]
    module = "src/App/"                         # defaults; "{module}" is replaced in strings

    [selection]
    query = "callers"                           # a named query of the open source
    args = { name = "App::DocumentObject::touch" }

    [[rules]]                                   # later rules override earlier ones
    match = { type = "Function", where = { file = { prefix = "{module}" } } }
    form = "card"
    fields = ["file", "line"]

    [[rules]]
    match = { edge = "CALLS" }
    style = "dashed"

    [arrangement]                               # one position (x, y, z) per node
    x = { rank = "USES_TYPE" }
    y = { band = "file", segments = 2 }
    z = { rank = "CALLS" }

    [camera]
    viewpoint = "face-xy"                       # or yaw / pitch in degrees

Every error names where it is (``rules[2].match.where.file``) and what is allowed there, so a
model that wrote the file can correct it.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from graphkit_core.perspective.arrange import AXES, ROWS, SPACING, Arrangement, Axis
from graphkit_core.perspective.camera import PROJECTIONS, VIEWPOINTS, Camera
from graphkit_core.perspective.compose import (
    ComposeError,
    Nest,
    Pose,
    parse_nest,
    parse_pose,
)
from graphkit_core.perspective.palette import palette

FORMS = ("dot", "name", "name-type", "card")
# ways to make a node stand out, besides colour (D33)
EMPHASES = ("none", "strong", "halo", "dashed", "bold")
TIERS = ("focus", "context", "background")
DIRECTIONS = ("out", "in", "both")
LINE_STYLES = ("solid", "dashed", "dotted")
OPERATORS = ("in", "prefix", "contains", "exists", "ne", "gt", "ge", "lt", "le")
_COLOR = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

# channel -> what it means and what it takes (the lingua, for people and models)
NODE_CHANNELS: Mapping[str, str] = MappingProxyType(
    {
        "form": f"level of detail: one of {', '.join(FORMS)}",
        "fields": "for form card: the properties listed, in order (default: the first four)",
        "color": "fill colour: '#rgb', '#rrggbb', or a palette colour's name or alias",
        "border_color": "border colour: '#rgb', '#rrggbb', or a palette name or alias",
        "text_color": "text colour: '#rgb', '#rrggbb', or a palette name or alias",
        "emphasis": f"standing out besides colour: one of {', '.join(EMPHASES)} (strong: a "
        "heavy border; halo: a glow around it; dashed: a dashed border; bold: a bold name)",
        "opacity": "0.0 (invisible) to 1.0 (opaque)",
        "depth": "0.0 (front) to 1.0 (back); by default from the tier: focus 0, context 0.5, "
        "background 1",
        "scale": "size factor, 0.25 to 2.0",
        "desaturate": "0.0 (full colour) to 1.0 (grey)",
    }
)
EDGE_CHANNELS: Mapping[str, str] = MappingProxyType(
    {
        "color": "line colour: '#rgb', '#rrggbb', or a palette name or alias",
        "style": f"line style: one of {', '.join(LINE_STYLES)}",
        "opacity": "0.0 to 1.0; an edge is never more opaque than its fainter end",
    }
)
NODE_MATCH = ("type", "id", "selected", "tier", "lens", "where")
EDGE_MATCH = ("edge", "where")
LATER = {
    "time axis": "an axis by first or last commit, once the graph has history",
    "fan of planes": "each relation family in its own 2D layout around the focus",
    "edges end-on": "rules that fade edges seen end-on from the camera",
}
TOP = (
    "name",
    "description",
    "tags",
    "params",
    "selection",
    "interest",
    "rules",
    "arrangement",
    "pose",
    "nest",
    "camera",
)
INTEREST = ("focus", "follow", "direction", "context")
AXIS_KINDS = ("rank", "band", "measure")
AXIS_KEYS = {
    "rank": ("rank", "reverse"),
    "band": ("band", "segments"),
    "measure": ("measure", "steps"),
}
CAMERA = ("viewpoint", "yaw", "pitch", "projection", "distance", "target", "fade_end_on")

VOCABULARY: Mapping[str, Any] = MappingProxyType(
    {
        "file": "TOML; top-level keys: " + ", ".join(TOP),
        "node_channels": dict(NODE_CHANNELS),
        "edge_channels": dict(EDGE_CHANNELS),
        "node_match": {
            "type": "node type name, or a list of them",
            "id": "node id, or a list of them",
            "selected": "true: only nodes selected in the view",
            "tier": f"interest tier, or a list of them: {', '.join(TIERS)} (needs [interest])",
            "lens": "a saved lens's name, or a list of them: nodes in any of them (D26)",
            "where": "property conditions, all must hold; overlay values from a results "
            "collection count as properties, named by job and quoted "
            '("dag-mutation.directness" = "direct")',
        },
        "edge_match": {
            "edge": "edge type name, or a list of them (required for an edge rule)",
            "where": "property conditions, all must hold",
        },
        "where": "{property = value} for equality, or {property = {op = value}} with op one of "
        + ", ".join(OPERATORS),
        "params": "defaults for '{name}' placeholders in strings; set when applying",
        "selection": "query (a named query of the source) and args; or lenses (saved lenses' "
        "names) and combine: all (in every lens, the default) or any",
        "interest": {
            "focus": "'selection' (the view's selection; the default) or a list of node ids",
            "follow": "edge types walked from the focus (default: all)",
            "direction": f"one of {', '.join(DIRECTIONS)} (default both)",
            "context": "nodes within this many steps of the focus are context (default 2); "
            "farther or unreachable ones are background; with no focus, every node is context",
        },
        "arrangement": {
            "x, y, z": "each axis bound to one of: {rank = edge type or list, reverse = bool} "
            "(layer along those edges, sources first); {band = property, segments = n} (one "
            "step per value, sorted; segments keeps leading path parts); {measure = property, "
            "steps = n} (a number scaled to 0..n). Unbound axes stay at 0",
            "spread": "the axis along which nodes sharing a place are stacked (default y)",
            "rows": f"places along the spread axis before nodes wrap into another column "
            f"(default {ROWS})",
            "spacing": f"scene units per step, per axis (default {dict(SPACING)})",
            "relation planes": "each pair of bound axes; face-on to a plane shows the edges "
            "that set its axes",
        },
        "pose": {
            "focus": "the node posed (a node id, or a '{param}')",
            "face": "top (its out ports along its bottom, what it reaches below), bottom (in "
            "ports along its top, what reaches it above), left or right",
            "weight": "edge property: a node stands under the port its heaviest edges use",
            "spacing": "{x, y}: scene units between nodes",
            "gap": "from the focus's centre to the first nodes",
            "stack": "nodes in a line away from the face before the next line starts beside it",
        },
        "nest": {
            "by": "properties, outermost first: a box (virtual container) per value",
            "contains": "edge types whose source contains its target (real containers)",
            "direction": "per level, outermost first: row or column",
            "wrap": "items per row (or column), per level",
            "spacing": "{x, y}: the cell of one node",
            "pad": "inside a box, around its members",
        },
        "camera": {
            "viewpoint": f"one of {', '.join(VIEWPOINTS)} (default face-xy)",
            "yaw, pitch": "degrees about the y and x axes, instead of a viewpoint",
            "projection": f"one of {', '.join(PROJECTIONS)} (default orthographic)",
            "distance": "for perspective projection: distance from the target",
            "target": "the point orbited: 'focus' (default), 'all', or a list of node ids",
            "fade_end_on": "true (default): edges and an axis's labels fade as they turn to "
            "point at the viewer",
        },
        "not_yet": dict(LATER),
    }
)


class PerspectiveError(ValueError):
    pass


def _fail(where: str, msg: str) -> PerspectiveError:
    return PerspectiveError(f"{where}: {msg}" if where else msg)


@dataclass(frozen=True)
class Selection:
    query: str | None = None  # a named query of the source, or
    args: Mapping[str, Any] = field(default_factory=dict)
    lenses: tuple[str, ...] = ()  # saved lenses' members (D26), the host finds them
    combine: str = "all"  # lenses: in all (intersection) or in any (union)


@dataclass(frozen=True)
class Interest:
    """How interested we are in each node: its distance from the focus, walked along
    ``follow`` edges, grouped into tiers (focus, context, background)."""

    focus: str | tuple[str, ...] = "selection"
    follow: tuple[str, ...] | None = None  # None: every edge type
    direction: str = "both"
    context: int = 2


@dataclass(frozen=True)
class Rule:
    kind: str  # "node" or "edge"
    match: Mapping[str, Any]
    set: Mapping[str, Any]  # channel -> value


@dataclass(frozen=True)
class Perspective:
    name: str
    description: str = ""
    tags: tuple[str, ...] = ()
    params: Mapping[str, Any] = field(default_factory=dict)
    selection: Selection | None = None
    rules: tuple[Rule, ...] = ()
    interest: Interest | None = None
    arrangement: Arrangement | None = None
    camera: Camera | None = None
    pose: Pose | None = None  # D30: a focus on one face, its ports by category
    nest: Nest | None = None  # D30: containers within containers

    def bind(self, **params: Any) -> Perspective:
        """This perspective with its parameters filled in ("{name}" in any string)."""
        values = {**self.params, **params}
        unknown = set(params) - set(self.params)
        if unknown:
            raise _fail("params", f"unknown {sorted(unknown)}; declared: {sorted(self.params)}")
        sel = None
        if self.selection is not None:
            sel = replace(self.selection, args=_subst(self.selection.args, values))
        rules = tuple(
            Rule(r.kind, _subst(r.match, values), _subst(r.set, values)) for r in self.rules
        )
        interest = self.interest
        if interest is not None and interest.focus != "selection":
            focus = _subst(list(interest.focus), values)
            flat = [f for x in focus for f in (x if isinstance(x, list | tuple) else [x])]
            interest = Interest(tuple(str(f) for f in flat), *_rest(interest))
        arrangement = self.arrangement
        if arrangement is not None:
            axes = {
                a: replace(
                    ax,
                    of=_subst(ax.of, values)
                    if isinstance(ax.of, str)
                    else tuple(_subst(list(ax.of), values)),
                )
                for a, ax in arrangement.axes.items()
            }
            arrangement = replace(arrangement, axes=MappingProxyType(axes))
        camera = self.camera
        if camera is not None and camera.target not in ("focus", "all"):
            focus = _subst(list(camera.target), values)
            flat = [f for x in focus for f in (x if isinstance(x, list | tuple) else [x])]
            camera = replace(camera, target=tuple(str(f) for f in flat))
        pose = self.pose
        if pose is not None:
            focus = _subst(pose.focus, values)
            if isinstance(focus, list | tuple):
                focus = focus[0] if focus else ""
            pose = replace(pose, focus=str(focus))
        return Perspective(
            self.name,
            self.description,
            self.tags,
            values,
            sel,
            rules,
            interest,
            arrangement,
            camera,
            pose,
            self.nest,
        )

    @property
    def lenses(self) -> tuple[str, ...]:
        """The lenses its rules match on, for the host to find their members."""
        names: list[str] = []
        for r in self.rules:
            v = r.match.get("lens") if r.kind == "node" else None
            names += [v] if isinstance(v, str) else list(v or ())
        return tuple(dict.fromkeys(names))

    @property
    def arranges(self) -> bool:
        """Whether it gives the nodes their places (an arrangement, a pose or a nest)."""
        return any(x is not None for x in (self.arrangement, self.pose, self.nest))

    @property
    def uses_selection(self) -> bool:
        if self.interest is not None and self.interest.focus == "selection":
            return True
        return any(r.kind == "node" and "selected" in r.match for r in self.rules)


def _rest(i: Interest) -> tuple:
    return i.follow, i.direction, i.context


def _subst(value: Any, params: Mapping[str, Any]) -> Any:
    if isinstance(value, str):
        whole = re.fullmatch(r"\{(\w+)\}", value)
        if whole and whole[1] in params:
            return params[whole[1]]  # keeps the parameter's type
        return re.sub(r"\{(\w+)\}", lambda m: str(params.get(m[1], m[0])), value)
    if isinstance(value, Mapping):
        return {k: _subst(v, params) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_subst(v, params) for v in value]
    return value


def _str_or_list(where: str, v: Any) -> None:
    if isinstance(v, str):
        return
    if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
        return
    raise _fail(where, "a string or a non-empty list of strings")


def _check_where(where: str, conds: Any) -> None:
    if not isinstance(conds, Mapping) or not conds:
        raise _fail(where, "a table of property conditions, e.g. {file = {prefix = 'src/'}}")
    for prop, cond in conds.items():
        if isinstance(cond, Mapping):
            if len(cond) != 1 or next(iter(cond)) not in OPERATORS:
                k = next(iter(cond), "field")
                raise _fail(
                    f"{where}.{prop}",
                    f"one operator of {', '.join(OPERATORS)}; for an overlay value, quote its "
                    f'name: "{prop}.{k}" = ...',
                )
            op, arg = next(iter(cond.items()))
            if op == "in" and not isinstance(arg, list):
                raise _fail(f"{where}.{prop}.in", "a list")
            if op == "exists" and not isinstance(arg, bool):
                raise _fail(f"{where}.{prop}.exists", "true or false")


def _check_color(where: str, v: Any) -> None:
    if isinstance(v, str) and (_COLOR.match(v) or palette().swatch(v) is not None):
        return
    names = ", ".join(sw.name for sw in palette().swatches)
    raise _fail(where, f"a colour '#rgb' or '#rrggbb', or a palette name ({names}), not {v!r}")


def _check_channel(where: str, kind: str, name: str, v: Any) -> None:
    if name.endswith("color") or name == "color":
        _check_color(where, v)
    elif name in ("opacity", "depth", "desaturate"):
        if isinstance(v, bool) or not isinstance(v, int | float) or not 0 <= v <= 1:
            raise _fail(where, "a number from 0.0 to 1.0")
    elif name == "scale":
        if isinstance(v, bool) or not isinstance(v, int | float) or not 0.25 <= v <= 2:
            raise _fail(where, "a number from 0.25 to 2.0")
    elif name == "emphasis":
        if v not in EMPHASES:
            raise _fail(where, f"one of {', '.join(EMPHASES)}, not {v!r}")
    elif name == "form":
        if v not in FORMS:
            raise _fail(where, f"one of {', '.join(FORMS)}, not {v!r}")
    elif name == "fields":
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise _fail(where, "a list of property names")
    elif name == "style" and v not in LINE_STYLES:
        raise _fail(where, f"one of {', '.join(LINE_STYLES)}, not {v!r}")


def _rule(i: int, raw: Any) -> Rule:
    at = f"rules[{i}]"
    if not isinstance(raw, Mapping):
        raise _fail(at, "a table with match and channels")
    match = raw.get("match", {})
    if not isinstance(match, Mapping):
        raise _fail(f"{at}.match", "a table")
    kind = "edge" if "edge" in match else "node"
    allowed_match = EDGE_MATCH if kind == "edge" else NODE_MATCH
    for k, v in match.items():
        if k not in allowed_match:
            raise _fail(f"{at}.match.{k}", f"unknown; a {kind} rule matches on {allowed_match}")
        if k in ("type", "id", "edge", "lens"):
            _str_or_list(f"{at}.match.{k}", v)
        elif k == "tier":
            _str_or_list(f"{at}.match.tier", v)
            bad = {v} - set(TIERS) if isinstance(v, str) else set(v) - set(TIERS)
            if bad:
                raise _fail(f"{at}.match.tier", f"tiers are {', '.join(TIERS)}, not {sorted(bad)}")
        elif k == "selected" and not isinstance(v, bool):
            raise _fail(f"{at}.match.selected", "true or false")
        elif k == "where":
            _check_where(f"{at}.match.where", v)
    channels = NODE_CHANNELS if kind == "node" else EDGE_CHANNELS
    sets = {k: v for k, v in raw.items() if k != "match"}
    if not sets:
        raise _fail(at, f"sets no channel; {kind} channels: {', '.join(channels)}")
    for k, v in sets.items():
        if k not in channels:
            raise _fail(
                f"{at}.{k}", f"not a {kind} channel; {kind} channels: {', '.join(channels)}"
            )
        _check_channel(f"{at}.{k}", kind, k, v)
    return Rule(kind, MappingProxyType(dict(match)), MappingProxyType(sets))


def parse(data: Mapping[str, Any]) -> Perspective:
    """A perspective from its dict form (as TOML gives it); raises PerspectiveError."""
    if not isinstance(data, Mapping):
        raise _fail("", "a perspective is a table")
    for k in data:
        if k in LATER:
            raise _fail(k, f"not supported yet: {LATER[k]}")
        if k not in TOP:
            raise _fail(k, f"unknown key; top-level keys: {', '.join(TOP)}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise _fail("name", "required, a non-empty string")
    desc = data.get("description", "")
    if not isinstance(desc, str):
        raise _fail("description", "a string")
    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise _fail("tags", "a list of strings")
    params = data.get("params", {})
    if not isinstance(params, Mapping):
        raise _fail("params", "a table of defaults, e.g. {module = 'src/App/'}")
    sel = None
    if "selection" in data:
        raw = data["selection"]
        if not isinstance(raw, Mapping):
            raise _fail("selection", "a table: query and args, or lenses and combine")
        extra = set(raw) - {"query", "args", "lenses", "combine"}
        if extra:
            raise _fail("selection", f"unknown {sorted(extra)}; keys: query, args, lenses, combine")
        if ("query" in raw) == ("lenses" in raw):
            raise _fail("selection", "query (a named query) or lenses (saved lenses), one of them")
        if "query" in raw:
            if not isinstance(raw["query"], str) or "combine" in raw:
                raise _fail("selection", "query: a string, with optional args")
            args = raw.get("args", {})
            if not isinstance(args, Mapping):
                raise _fail("selection.args", "a table")
            sel = Selection(raw["query"], MappingProxyType(dict(args)))
        else:
            lenses = raw["lenses"]
            if isinstance(lenses, str):
                lenses = [lenses]
            if not lenses or not all(isinstance(x, str) and x for x in lenses) or "args" in raw:
                raise _fail("selection.lenses", "a lens's name, or a list of them")
            how = raw.get("combine", "all")
            if how not in ("all", "any"):
                raise _fail("selection.combine", "all (in every lens) or any (in some lens)")
            sel = Selection(lenses=tuple(lenses), combine=how)
    interest = _interest(data["interest"]) if "interest" in data else None
    rules = data.get("rules", [])
    if interest is None and isinstance(rules, list):
        for i, r in enumerate(rules):
            if isinstance(r, Mapping) and isinstance(r.get("match"), Mapping):
                if "tier" in r["match"]:
                    raise _fail(f"rules[{i}].match.tier", "needs an [interest] table")
    if not isinstance(rules, list):
        raise _fail("rules", "an array of tables ([[rules]])")
    shapes = [k for k in ("arrangement", "pose", "nest") if k in data]
    if len(shapes) > 1:
        raise _fail(shapes[1], f"one of arrangement, pose or nest; this has {', '.join(shapes)}")
    try:
        pose = parse_pose(data["pose"]) if "pose" in data else None
        nest = parse_nest(data["nest"]) if "nest" in data else None
    except ComposeError as exc:
        raise PerspectiveError(str(exc)) from None
    return Perspective(
        pose=pose,
        nest=nest,
        name=name.strip(),
        description=desc,
        tags=tuple(tags),
        params=MappingProxyType(dict(params)),
        selection=sel,
        rules=tuple(_rule(i, r) for i, r in enumerate(rules)),
        interest=interest,
        arrangement=_arrangement(data["arrangement"]) if "arrangement" in data else None,
        camera=_camera(data["camera"]) if "camera" in data else None,
    )


def _number(where: str, v: Any, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not lo <= v <= hi:
        raise _fail(where, f"a number from {lo:g} to {hi:g}")
    return float(v)


def _axis(at: str, raw: Any) -> Axis:
    if not isinstance(raw, Mapping):
        raise _fail(at, f"a table with one of {', '.join(AXIS_KINDS)}, e.g. {{rank = 'CALLS'}}")
    kinds = [k for k in AXIS_KINDS if k in raw]
    if len(kinds) != 1:
        raise _fail(at, f"exactly one of {', '.join(AXIS_KINDS)}")
    kind = kinds[0]
    for k in raw:
        if k not in AXIS_KEYS[kind]:
            raise _fail(f"{at}.{k}", f"unknown for {kind}; keys: {', '.join(AXIS_KEYS[kind])}")
    of = raw[kind]
    if kind == "rank":
        _str_or_list(f"{at}.rank", of)
        reverse = raw.get("reverse", False)
        if not isinstance(reverse, bool):
            raise _fail(f"{at}.reverse", "true or false")
        return Axis("rank", (of,) if isinstance(of, str) else tuple(of), reverse=reverse)
    if not isinstance(of, str) or not of:
        raise _fail(f"{at}.{kind}", "a property name")
    if kind == "band":
        segments = raw.get("segments")
        if segments is not None and (
            isinstance(segments, bool) or not isinstance(segments, int) or segments < 1
        ):
            raise _fail(f"{at}.segments", "a whole number, 1 or more")
        return Axis("band", of, segments=segments)
    return Axis("measure", of, steps=_number(f"{at}.steps", raw.get("steps", 10), 1, 1000))


def _arrangement(raw: Any) -> Arrangement:
    keys = (*AXES, "spread", "spacing", "rows")
    if not isinstance(raw, Mapping):
        raise _fail("arrangement", f"a table with {', '.join(keys)}")
    for k in raw:
        if k not in keys:
            raise _fail(f"arrangement.{k}", f"unknown; keys: {', '.join(keys)}")
    axes = {a: _axis(f"arrangement.{a}", raw[a]) for a in AXES if a in raw}
    if not axes:
        raise _fail("arrangement", "binds no axis; bind x, y or z")
    spread = raw.get("spread", "y")
    if spread not in AXES:
        raise _fail("arrangement.spread", f"one of {', '.join(AXES)}")
    spacing = dict(SPACING)
    given = raw.get("spacing", {})
    if not isinstance(given, Mapping):
        raise _fail("arrangement.spacing", "a table, e.g. {x = 300}")
    for a, v in given.items():
        if a not in AXES:
            raise _fail(f"arrangement.spacing.{a}", f"one of {', '.join(AXES)}")
        spacing[a] = _number(f"arrangement.spacing.{a}", v, 1, 10000)
    rows = raw.get("rows", ROWS)
    if isinstance(rows, bool) or not isinstance(rows, int) or not 1 <= rows <= 1000:
        raise _fail("arrangement.rows", "a whole number from 1 to 1000")
    return Arrangement(MappingProxyType(axes), spread, MappingProxyType(spacing), rows)


def _camera(raw: Any) -> Camera:
    if not isinstance(raw, Mapping):
        raise _fail("camera", f"a table with {', '.join(CAMERA)}")
    for k in raw:
        if k not in CAMERA:
            raise _fail(f"camera.{k}", f"unknown; keys: {', '.join(CAMERA)}")
    if "viewpoint" in raw and ("yaw" in raw or "pitch" in raw):
        raise _fail("camera", "a viewpoint or yaw / pitch, not both")
    yaw, pitch = 0.0, 0.0
    if "viewpoint" in raw:
        if raw["viewpoint"] not in VIEWPOINTS:
            raise _fail("camera.viewpoint", f"one of {', '.join(VIEWPOINTS)}")
        yaw, pitch = VIEWPOINTS[raw["viewpoint"]]
    yaw = _number("camera.yaw", raw.get("yaw", yaw), -360, 360) % 360
    pitch = _number("camera.pitch", raw.get("pitch", pitch), -90, 90)
    projection = raw.get("projection", "orthographic")
    if projection not in PROJECTIONS:
        raise _fail("camera.projection", f"one of {', '.join(PROJECTIONS)}")
    distance = _number("camera.distance", raw.get("distance", 2000), 100, 100000)
    target = raw.get("target", "focus")
    if target not in ("focus", "all"):
        _str_or_list("camera.target", target)
        target = (target,) if isinstance(target, str) else tuple(target)
    fade = raw.get("fade_end_on", True)
    if not isinstance(fade, bool):
        raise _fail("camera.fade_end_on", "true or false")
    return Camera(yaw, pitch, projection, distance, target, fade)


def _interest(raw: Any) -> Interest:
    if not isinstance(raw, Mapping):
        raise _fail("interest", f"a table with {', '.join(INTEREST)}")
    for k in raw:
        if k not in INTEREST:
            raise _fail(f"interest.{k}", f"unknown; keys: {', '.join(INTEREST)}")
    focus = raw.get("focus", "selection")
    if focus != "selection":
        _str_or_list("interest.focus", focus)
        focus = (focus,) if isinstance(focus, str) else tuple(focus)
    follow = raw.get("follow")
    if follow is not None:
        _str_or_list("interest.follow", follow)
        follow = (follow,) if isinstance(follow, str) else tuple(follow)
    direction = raw.get("direction", "both")
    if direction not in DIRECTIONS:
        raise _fail("interest.direction", f"one of {', '.join(DIRECTIONS)}, not {direction!r}")
    context = raw.get("context", 2)
    if isinstance(context, bool) or not isinstance(context, int) or not 0 <= context <= 10:
        raise _fail("interest.context", "a whole number of steps, 0 to 10")
    return Interest(focus, follow, direction, context)


def loads(text: str) -> Perspective:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PerspectiveError(f"not valid TOML: {exc}") from None
    return parse(data)


def load(path: str | Path) -> Perspective:
    return loads(Path(path).read_text(encoding="utf-8"))
