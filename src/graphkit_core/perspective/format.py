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

    [[rules]]                                   # an outline per family of types
    match = { type = ["Decision"] }
    outline = "diamond"

    [[rule_sets]]                               # D65: one per intent; the person chooses one
    name = "check-then-do"
    title = "Check, then do"
    intent = "what it refuses before it changes anything"
    applies_to = ["Decision", "Raise"]          # node types that must be present
    from = "owner, 2026-12-17"                  # provenance
    compose = ["checks-first"]                  # composite rules, by name

    [[compose]]                                 # a composite rule: match, gather, present
    name = "checks-first"
    match = { pattern = "guard" }
    gather = { how = "before-first-change" }
    present = { form = "repeat", label = "Checks before writing" }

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
from collections.abc import Iterable, Mapping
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
from graphkit_core.perspective.compose_rules import (
    COMPOSE_VOCABULARY,
    CompositeRule,
    CompositeRuleError,
    parse_composites,
)
from graphkit_core.perspective.palette import palette

FORMS = ("dot", "name", "name-type", "card")
# ways to make a node stand out, besides colour (D33)
EMPHASES = ("none", "strong", "halo", "dashed", "bold")
TIERS = ("focus", "context", "background")
# a node's outline (D65): families of types become ordinary rules (match type in [...])
OUTLINES = ("box", "cylinder", "pill", "diamond", "hexagon", "slanted")
# the side where lines come into a node (D65): facing (the side facing the line's other end), or a
# fixed side, as flowcharts bring the path into a decision at its top (or left, left to right)
ENTRIES = ("facing", "top", "left", "right", "bottom")
# how a line ends at its node: facing, whatever the node's entry (a note line, not the path)
ATTACHES = ("facing",)
# where a rule comes from, least weighty first: between rules equally specific, the later layer
# wins (D65). A perspective's own rules are the graph type's; a rule set's are its intent's.
LAYERS = ("graph-type", "intent", "person")
# how specific an anchored rule is (D65, as CSS: the rule that picks out fewer nodes wins): an id
# beats a condition (where, tier, lens, selected, intent), a condition beats a type, a type its
# supertype, a supertype any rule anchored to none of them; a rule counts by its most specific part
SPECIFICITY = {
    "id": 4,
    "where": 3,
    "tier": 3,
    "lens": 3,
    "selected": 3,
    "intent": 3,
    "type": 2,
    "supertype": 1,
}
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
        "outline": f"the node's outline: one of {', '.join(OUTLINES)} (default: the view's own "
        "rounded box); a family of types is one rule, e.g. match type = [...], outline = diamond",
        "note": "a property shown in a small note under the node when the view is zoomed in "
        "close or the node is selected (e.g. its source lines)",
        "entry": f"the side where lines come into the node: one of {', '.join(ENTRIES)} "
        "(default facing: the side facing the line's other end); e.g. a decision's path comes "
        "in at its top in a top-down flow, at its left in a left-to-right one",
        "exit": f"the side where lines leave the node: one of {', '.join(ENTRIES)} (default "
        "facing); e.g. a step in a top-down flow takes its path in at its top and out at its "
        "bottom, and the layout puts what follows below it",
        "rich": "true: drawn as a rich node, with its offers and room to read (D67); by default "
        "only the cursor of a query being authored is, and a rule composing a kind of view may "
        "make others rich",
    }
)
EDGE_CHANNELS: Mapping[str, str] = MappingProxyType(
    {
        "color": "line colour: '#rgb', '#rrggbb', or a palette name or alias",
        "style": f"line style: one of {', '.join(LINE_STYLES)}",
        "opacity": "0.0 to 1.0; an edge is never more opaque than its fainter end",
        "attach": f"how the line ends at its nodes: one of {', '.join(ATTACHES)} (it ignores the "
        "nodes' entry and exit and keeps to the facing sides; for note lines that point at a node "
        "and are not part of the path)",
    }
)
NODE_MATCH = ("type", "id", "supertype", "intent", "selected", "tier", "lens", "where")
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
    "from",
    "rule_sets",
    "compose",
    "chosen",
)
RULE_SET = ("name", "title", "intent", "applies_to", "from", "layer", "rules", "compose", "propose")
PROPOSALS = {"code-order": ("kind", "file", "function")}
INTEREST = ("focus", "follow", "direction", "context")
AXIS_KINDS = ("rank", "band", "measure")
AXIS_KEYS = {
    "rank": ("rank", "reverse"),
    "band": ("band", "segments"),
    "measure": ("measure", "steps", "unit"),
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
            "supertype": "a supertype name, or a list of them: a node type's style "
            "'supertype' (followed up), or another label the node has",
            "intent": "the chosen rule set's name, or a list of them: the rule holds only "
            "while that intent is chosen",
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
        "names) and combine: all (in every lens, the default) or any; or nodes (node ids, "
        "exactly these) and source (the source they were kept from)",
        "chosen": "the name of the rule set that is chosen when the perspective is opened",
        "interest": {
            "focus": "'selection' (the view's selection; the default) or a list of node ids "
            "or names (a name: the nodes whose label is exactly it, e.g. '{target}')",
            "follow": "edge types walked from the focus (default: all)",
            "direction": f"one of {', '.join(DIRECTIONS)} (default both)",
            "context": "nodes within this many steps of the focus are context (default 2); "
            "farther or unreachable ones are background; with no focus, every node is context",
        },
        "arrangement": {
            "x, y, z": "each axis bound to one of: {rank = edge type or list, reverse = bool} "
            "(layer along those edges, sources first); {band = property, segments = n} (one "
            "step per value, sorted; segments keeps leading path parts); {measure = property, "
            "steps = n} (a number scaled to 0..n), or {measure = property, unit = u} (the "
            "number itself, times u steps). Unbound axes stay at 0",
            "room": "reflow (the layout follows what is shown): places the data gives (a "
            "measure with unit) with no shown node collapse, no step wider than one spacing; "
            "seen face-on, a node takes the height it needs, pushing the rows below it down; "
            "default on with a unit axis, off otherwise; true or false says so",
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
        "specificity": "rules are order-free, as CSS: a rule anchored to an id beats one with a "
        "condition (where, tier, lens, selected, intent), a condition beats a type, a type beats "
        "a supertype, a supertype beats any other (a rule counts by its most specific part); "
        "between rules equally "
        "specific, the layer decides (graph-type < intent < person); only between rules equal "
        "in both does the later one in the file win",
        "from": "provenance: who or what wrote it (a file, a person, a model, a generator with "
        "its run); a perspective, a rule set, a rule and a composite rule may each say it",
        "rule_sets": {
            "name": "required; what the person chooses (the chosen one is the view's intent)",
            "title": "shown in the choice (default: the name)",
            "intent": "words: what the person wants to see with it",
            "applies_to": "node types that must all be present for the set to be offered",
            "layer": f"one of {', '.join(LAYERS)} (default intent)",
            "rules": "look rules of their own, as [[rules]]; in force while the set is chosen",
            "compose": "the composite rules it runs, by name ([[compose]])",
            "propose": "{kind = 'code-order', file, function}: the code change that would match "
            "the view, as a diff; never applied",
        },
        "compose": dict(COMPOSE_VOCABULARY),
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
    nodes: tuple[str, ...] = ()  # or exactly these nodes, as a view kept them (D77)
    source: str = ""  # nodes: the source they were kept from, to say so where they are missing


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
    layer: str = "graph-type"  # LAYERS: between rules equally specific, the later layer wins
    provenance: str = ""  # who or what wrote it ("from")

    @property
    def specificity(self) -> int:
        """How specific its anchor is (D65): id 4, a condition 3, type 2, supertype 1, none 0."""
        if self.kind != "node":
            return 0
        return max((v for k, v in SPECIFICITY.items() if k in self.match), default=0)

    @property
    def weight(self) -> tuple[int, int]:
        """What orders it among the rules in force: specificity, then layer."""
        return self.specificity, LAYERS.index(self.layer)


@dataclass(frozen=True)
class RuleSet:
    """A collection of rules for one intent (D65): look rules of its own and composite rules,
    offered when the node types it ``applies_to`` are all present."""

    name: str
    title: str = ""
    intent: str = ""  # words: what the person wants to see
    applies_to: tuple[str, ...] = ()
    provenance: str = ""
    layer: str = "intent"
    rules: tuple[Rule, ...] = ()
    compose: tuple[str, ...] = ()  # composite rules' names
    propose: Mapping[str, Any] | None = None  # {kind: code-order, file, function}

    def fits(self, types: Iterable[str]) -> bool:
        """Whether every node type it applies to is among ``types``."""
        have = set(types)
        return all(t in have for t in self.applies_to)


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
    provenance: str = ""  # who or what wrote it ("from", D65)
    rule_sets: tuple[RuleSet, ...] = ()  # D65: one per intent
    composites: tuple[CompositeRule, ...] = ()  # D65: [[compose]], by name from the sets
    chosen: str | None = None  # the rule set chosen: the view's intent

    @property
    def plain(self) -> bool:
        """It says which nodes, not how they look: drawn as with no perspective (D77)."""
        looks = (self.rules, self.rule_sets, self.interest, self.arrangement, self.pose, self.nest)
        return not any(looks)

    # ---- rule sets (D65) -----------------------------------------------------------------
    def rule_set(self, name: str) -> RuleSet:
        for s in self.rule_sets:
            if s.name == name:
                return s
        raise KeyError(f"no rule set {name!r}; sets: {', '.join(s.name for s in self.rule_sets)}")

    def choose(self, name: str | None) -> Perspective:
        """This perspective with the rule set ``name`` chosen (None: none)."""
        if name is not None:
            self.rule_set(name)
        return replace(self, chosen=name)

    @property
    def chosen_set(self) -> RuleSet | None:
        return self.rule_set(self.chosen) if self.chosen is not None else None

    @property
    def in_force(self) -> tuple[Rule, ...]:
        """The rules that set the looks: its own, then the chosen set's (indices in a look's
        ``rules`` count in this order)."""
        chosen = self.chosen_set
        return self.rules + (chosen.rules if chosen is not None else ())

    @property
    def composing(self) -> tuple[CompositeRule, ...]:
        """The composite rules the chosen set runs."""
        chosen = self.chosen_set
        if chosen is None:
            return ()
        by_name = {c.name: c for c in self.composites}
        return tuple(by_name[n] for n in chosen.compose)

    def composite(self, name: str) -> CompositeRule:
        for c in self.composites:
            if c.name == name:
                return c
        raise KeyError(f"no composite rule {name!r}")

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
            replace(r, match=_subst(r.match, values), set=_subst(r.set, values)) for r in self.rules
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
        return replace(
            self,
            params=values,
            selection=sel,
            rules=rules,
            interest=interest,
            arrangement=arrangement,
            camera=camera,
            pose=pose,
        )

    @property
    def lenses(self) -> tuple[str, ...]:
        """The lenses its rules match on, for the host to find their members."""
        names: list[str] = []
        for r in self.in_force:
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
        return any(r.kind == "node" and "selected" in r.match for r in self.in_force)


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
    elif name == "outline":
        if v not in OUTLINES:
            raise _fail(where, f"one of {', '.join(OUTLINES)}, not {v!r}")
    elif name in ("entry", "exit"):
        if v not in ENTRIES:
            raise _fail(where, f"one of {', '.join(ENTRIES)}, not {v!r}")
    elif name == "attach":
        if v not in ATTACHES:
            raise _fail(where, f"one of {', '.join(ATTACHES)}, not {v!r}")
    elif name == "rich":
        if not isinstance(v, bool):
            raise _fail(where, "true or false")
    elif name == "note":
        if not isinstance(v, str) or not v:
            raise _fail(where, "a property name")
    elif name == "style" and v not in LINE_STYLES:
        raise _fail(where, f"one of {', '.join(LINE_STYLES)}, not {v!r}")


def _rule(i: int, raw: Any, at: str = "", layer: str = "graph-type") -> Rule:
    at = at or f"rules[{i}]"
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
        if k in ("type", "id", "edge", "lens", "supertype", "intent"):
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
    provenance = raw.get("from", "")
    if not isinstance(provenance, str):
        raise _fail(f"{at}.from", "a string: who or what wrote the rule")
    sets = {k: v for k, v in raw.items() if k not in ("match", "from")}
    if not sets:
        raise _fail(at, f"sets no channel; {kind} channels: {', '.join(channels)}")
    for k, v in sets.items():
        if k not in channels:
            raise _fail(
                f"{at}.{k}", f"not a {kind} channel; {kind} channels: {', '.join(channels)}"
            )
        _check_channel(f"{at}.{k}", kind, k, v)
    return Rule(kind, MappingProxyType(dict(match)), MappingProxyType(sets), layer, provenance)


def _strings(where: str, v: Any) -> tuple[str, ...]:
    if isinstance(v, str):
        return (v,)
    if isinstance(v, list) and all(isinstance(x, str) and x for x in v):
        return tuple(v)
    raise _fail(where, "a string or a list of strings")


def _rule_set(i: int, raw: Any, composites: Mapping[str, CompositeRule]) -> RuleSet:
    at = f"rule_sets[{i}]"
    if not isinstance(raw, Mapping):
        raise _fail(at, f"a table with {', '.join(RULE_SET)}")
    for k in raw:
        if k not in RULE_SET:
            raise _fail(f"{at}.{k}", f"unknown; keys: {', '.join(RULE_SET)}")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise _fail(f"{at}.name", "required, a non-empty string")
    for k in ("title", "intent", "from"):
        if not isinstance(raw.get(k, ""), str):
            raise _fail(f"{at}.{k}", "a string")
    layer = raw.get("layer", "intent")
    if layer not in LAYERS:
        raise _fail(f"{at}.layer", f"one of {', '.join(LAYERS)}, not {layer!r}")
    rules = raw.get("rules", [])
    if not isinstance(rules, list):
        raise _fail(f"{at}.rules", "an array of rules, as [[rules]]")
    compose = _strings(f"{at}.compose", raw.get("compose", []))
    for c in compose:
        if c not in composites:
            known = ", ".join(composites) or "none"
            raise _fail(f"{at}.compose", f"no composite rule {c!r}; [[compose]] has {known}")
    propose = raw.get("propose")
    if propose is not None:
        if not isinstance(propose, Mapping) or propose.get("kind") not in PROPOSALS:
            raise _fail(f"{at}.propose", f"a table whose kind is one of {', '.join(PROPOSALS)}")
        keys = PROPOSALS[propose["kind"]]
        for k in keys:
            if not isinstance(propose.get(k), str) or not propose[k]:
                raise _fail(f"{at}.propose.{k}", "required, a string")
        if extra := set(propose) - set(keys):
            raise _fail(f"{at}.propose", f"unknown {sorted(extra)}; keys: {', '.join(keys)}")
        propose = MappingProxyType(dict(propose))
    return RuleSet(
        name=name.strip(),
        title=raw.get("title", "") or name.strip(),
        intent=raw.get("intent", ""),
        applies_to=_strings(f"{at}.applies_to", raw.get("applies_to", [])),
        provenance=raw.get("from", ""),
        layer=layer,
        rules=tuple(_rule(k, r, f"{at}.rules[{k}]", layer) for k, r in enumerate(rules)),
        compose=compose,
        propose=propose,
    )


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
    provenance = data.get("from", "")
    if not isinstance(provenance, str):
        raise _fail("from", "a string: who or what wrote it")
    try:
        composites = parse_composites(data.get("compose", []))
    except CompositeRuleError as exc:
        raise PerspectiveError(str(exc)) from None
    by_name = {c.name: c for c in composites}
    raw_sets = data.get("rule_sets", [])
    if not isinstance(raw_sets, list):
        raise _fail("rule_sets", "an array of tables ([[rule_sets]])")
    rule_sets = tuple(_rule_set(i, r, by_name) for i, r in enumerate(raw_sets))
    names = [s.name for s in rule_sets]
    if twice := sorted({n for n in names if names.count(n) > 1}):
        raise _fail("rule_sets", f"names are unique; twice: {twice}")
    chosen = data.get("chosen")
    if chosen is not None and chosen not in names:
        raise _fail("chosen", f"one of the rule sets: {', '.join(names) or 'there are none'}")
    params = data.get("params", {})
    if not isinstance(params, Mapping):
        raise _fail("params", "a table of defaults, e.g. {module = 'src/App/'}")
    sel = None
    if "selection" in data:
        raw = data["selection"]
        if not isinstance(raw, Mapping):
            raise _fail("selection", "a table: query and args, lenses and combine, or nodes")
        keys = ("query", "args", "lenses", "combine", "nodes", "source")
        extra = set(raw) - set(keys)
        if extra:
            raise _fail("selection", f"unknown {sorted(extra)}; keys: {', '.join(keys)}")
        if sum(k in raw for k in ("query", "lenses", "nodes")) != 1:
            raise _fail(
                "selection",
                "query (a named query), lenses (saved lenses) or nodes (their ids), one of them",
            )
        if "source" in raw and "nodes" not in raw:
            raise _fail("selection.source", "goes with nodes")
        if "nodes" in raw:
            nodes, source = raw["nodes"], raw.get("source", "")
            if not isinstance(nodes, list) or not nodes or {"args", "combine"} & set(raw):
                raise _fail("selection.nodes", "a list of node ids, not empty")
            if not all(isinstance(x, str) and x for x in nodes):
                raise _fail("selection.nodes", "node ids are strings")
            if not isinstance(source, str):
                raise _fail("selection.source", "a string: the source's name")
            sel = Selection(nodes=tuple(dict.fromkeys(nodes)), source=source)
        elif "query" in raw:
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
        provenance=provenance,
        rule_sets=rule_sets,
        composites=composites,
        chosen=chosen,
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
    if "unit" in raw and "steps" in raw:
        raise _fail(at, "steps (scaled to 0..steps) or unit (the value itself), not both")
    if "unit" in raw:
        return Axis("measure", of, unit=_number(f"{at}.unit", raw["unit"], 0.001, 1000))
    return Axis("measure", of, steps=_number(f"{at}.steps", raw.get("steps", 10), 1, 1000))


def _arrangement(raw: Any) -> Arrangement:
    keys = (*AXES, "spread", "spacing", "rows", "room")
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
    room = raw.get("room")
    if room is not None and not isinstance(room, bool):
        raise _fail("arrangement.room", "true or false")
    return Arrangement(MappingProxyType(axes), spread, MappingProxyType(spacing), rows, room)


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
