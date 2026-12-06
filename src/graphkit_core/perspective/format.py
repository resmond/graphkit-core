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

Every error names where it is (``rules[2].match.where.file``) and what is allowed there, so a
model that wrote the file can correct it.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

FORMS = ("dot", "name", "name-type", "card")
LINE_STYLES = ("solid", "dashed", "dotted")
OPERATORS = ("in", "prefix", "contains", "exists", "ne", "gt", "ge", "lt", "le")
_COLOR = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

# channel -> what it means and what it takes (the lingua, for people and models)
NODE_CHANNELS: Mapping[str, str] = MappingProxyType(
    {
        "form": f"level of detail: one of {', '.join(FORMS)}",
        "fields": "for form card: the properties listed, in order (default: the first four)",
        "color": "fill colour, '#rgb' or '#rrggbb'",
        "border_color": "border colour, '#rgb' or '#rrggbb'",
        "text_color": "text colour, '#rgb' or '#rrggbb'",
        "opacity": "0.0 (invisible) to 1.0 (opaque)",
    }
)
EDGE_CHANNELS: Mapping[str, str] = MappingProxyType(
    {
        "color": "line colour, '#rgb' or '#rrggbb'",
        "style": f"line style: one of {', '.join(LINE_STYLES)}",
        "opacity": "0.0 to 1.0; an edge is never more opaque than its fainter end",
    }
)
NODE_MATCH = ("type", "id", "selected", "where")
EDGE_MATCH = ("edge", "where")
LATER = {
    "interest": "interest tiers come in step 2",
    "arrangement": "arrangement and relation planes come in step 3",
    "camera": "the camera comes in step 3",
}
TOP = ("name", "description", "tags", "params", "selection", "rules")

VOCABULARY: Mapping[str, Any] = MappingProxyType(
    {
        "file": "TOML; top-level keys: " + ", ".join(TOP),
        "node_channels": dict(NODE_CHANNELS),
        "edge_channels": dict(EDGE_CHANNELS),
        "node_match": {
            "type": "node type name, or a list of them",
            "id": "node id, or a list of them",
            "selected": "true: only nodes selected in the view",
            "where": "property conditions, all must hold",
        },
        "edge_match": {
            "edge": "edge type name, or a list of them (required for an edge rule)",
            "where": "property conditions, all must hold",
        },
        "where": "{property = value} for equality, or {property = {op = value}} with op one of "
        + ", ".join(OPERATORS),
        "params": "defaults for '{name}' placeholders in strings; set when applying",
        "selection": "query (a named query of the source) and args",
        "not_yet": dict(LATER),
    }
)


class PerspectiveError(ValueError):
    pass


def _fail(where: str, msg: str) -> PerspectiveError:
    return PerspectiveError(f"{where}: {msg}" if where else msg)


@dataclass(frozen=True)
class Selection:
    query: str
    args: Mapping[str, Any] = field(default_factory=dict)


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

    def bind(self, **params: Any) -> Perspective:
        """This perspective with its parameters filled in ("{name}" in any string)."""
        values = {**self.params, **params}
        unknown = set(params) - set(self.params)
        if unknown:
            raise _fail("params", f"unknown {sorted(unknown)}; declared: {sorted(self.params)}")
        sel = None
        if self.selection is not None:
            sel = Selection(self.selection.query, _subst(self.selection.args, values))
        rules = tuple(
            Rule(r.kind, _subst(r.match, values), _subst(r.set, values)) for r in self.rules
        )
        return Perspective(self.name, self.description, self.tags, values, sel, rules)

    @property
    def uses_selection(self) -> bool:
        return any(r.kind == "node" and "selected" in r.match for r in self.rules)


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
                raise _fail(f"{where}.{prop}", f"one operator of {', '.join(OPERATORS)}")
            op, arg = next(iter(cond.items()))
            if op == "in" and not isinstance(arg, list):
                raise _fail(f"{where}.{prop}.in", "a list")
            if op == "exists" and not isinstance(arg, bool):
                raise _fail(f"{where}.{prop}.exists", "true or false")


def _check_color(where: str, v: Any) -> None:
    if not isinstance(v, str) or not _COLOR.match(v):
        raise _fail(where, f"a colour '#rgb' or '#rrggbb', not {v!r}")


def _check_channel(where: str, kind: str, name: str, v: Any) -> None:
    if name.endswith("color") or name == "color":
        _check_color(where, v)
    elif name == "opacity":
        if isinstance(v, bool) or not isinstance(v, int | float) or not 0 <= v <= 1:
            raise _fail(where, "a number from 0.0 to 1.0")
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
        if k in ("type", "id", "edge"):
            _str_or_list(f"{at}.match.{k}", v)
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
        if not isinstance(raw, Mapping) or not isinstance(raw.get("query"), str):
            raise _fail("selection", "a table with query (a string) and optional args")
        extra = set(raw) - {"query", "args"}
        if extra:
            raise _fail("selection", f"unknown {sorted(extra)}; keys: query, args")
        args = raw.get("args", {})
        if not isinstance(args, Mapping):
            raise _fail("selection.args", "a table")
        sel = Selection(raw["query"], MappingProxyType(dict(args)))
    rules = data.get("rules", [])
    if not isinstance(rules, list):
        raise _fail("rules", "an array of tables ([[rules]])")
    return Perspective(
        name=name.strip(),
        description=desc,
        tags=tuple(tags),
        params=MappingProxyType(dict(params)),
        selection=sel,
        rules=tuple(_rule(i, r) for i, r in enumerate(rules)),
    )


def loads(text: str) -> Perspective:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PerspectiveError(f"not valid TOML: {exc}") from None
    return parse(data)


def load(path: str | Path) -> Perspective:
    return loads(Path(path).read_text(encoding="utf-8"))
