"""Walk templates (qt-graphkit D35, slice 4): named walks to start from, with parameters.

A walk is most often started from a template and taken further, by the person or by a model
in tandem (each edit is a step of the same trail). A template is a walk's dict form whose
string values may be ``$name`` placeholders, with each parameter's meaning and default:

    name = "Callers of a function"
    description = "What calls a function, and what calls those."

    [params.name]
    about = "the function's name"
    default = "execute"

    [walk.focus]
    label = "Function"
    where = { name = "$name" }

    [[walk.steps]]
    relationship = "CALLS"
    direction = "in"

``bind`` fills the placeholders (a value given, else the default) and returns the walk.
``template_from`` turns a walk into a template: each value its focus matches on becomes a
parameter, with the value as its default; a focus on given nodes stays as it is.
``TemplateStore`` reads templates from a folder of TOML files (one per template, named by its
slug), and from read-only folders shipped with a host (built-in ones); it saves to the first.
No UI toolkit here.
"""

from __future__ import annotations

import copy
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.perspective.store import slug
from graphkit_core.perspective.write import _key, _value
from graphkit_core.schema import Schema, WalkError, parse_walk


class TemplateError(ValueError):
    """A template that cannot be read, or bound with the values given."""


@dataclass(frozen=True)
class Param:
    about: str = ""
    default: Any = None


@dataclass(frozen=True)
class WalkTemplate:
    name: str
    walk: Mapping[str, Any]
    description: str = ""
    params: Mapping[str, Param] = field(default_factory=dict)
    builtin: bool = False

    def describe(self) -> dict[str, Any]:
        """A short form for people and models."""
        return {
            "name": self.name,
            "description": self.description,
            "params": {k: {"about": p.about, "default": p.default} for k, p in self.params.items()},
            "walk": dict(self.walk),
            "builtin": self.builtin,
        }


def _fill(value: Any, args: Mapping[str, Any], used: set[str]) -> Any:
    if isinstance(value, str) and value.startswith("$") and len(value) > 1:
        name = value[1:]
        if name not in args:
            raise TemplateError(f"${name}: not a parameter of this template")
        used.add(name)
        return args[name]
    if isinstance(value, Mapping):
        return {k: _fill(v, args, used) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, args, used) for v in value]
    return value


def bind(
    template: WalkTemplate, args: Mapping[str, Any] | None = None, schema: Schema | None = None
) -> dict[str, Any]:
    """The template's walk with its placeholders filled (``args``, else the defaults),
    checked against ``schema`` when given."""
    args = dict(args or {})
    unknown = set(args) - set(template.params)
    if unknown:
        raise TemplateError(
            f"{', '.join(sorted(unknown))}: not a parameter; "
            f"parameters: {', '.join(template.params) or 'none'}"
        )
    values = {k: args.get(k, p.default) for k, p in template.params.items()}
    missing = [k for k, v in values.items() if v is None]
    if missing:
        raise TemplateError(f"{', '.join(missing)}: needs a value (no default)")
    walk = _fill(copy.deepcopy(dict(template.walk)), values, set())
    try:
        return parse_walk(walk, schema).to_dict()
    except WalkError as exc:
        raise TemplateError(f"{template.name}: {exc}") from None


def template_from(walk: Mapping[str, Any], name: str, description: str = "") -> WalkTemplate:
    """A template of ``walk``: the values its focus matches on become parameters."""
    data = copy.deepcopy(dict(walk))
    params: dict[str, Param] = {}
    where = (data.get("focus") or {}).get("where") or {}
    for k, v in list(where.items()):
        if isinstance(v, str | int | float) and not isinstance(v, bool):
            params[k] = Param(f"the focus's {k}", v)
            where[k] = f"${k}"
    data.pop("skip", None)  # nodes left out of one walk are not part of the recipe
    return WalkTemplate(name, data, description, params)


def _toml(t: WalkTemplate) -> str:
    parts = [f"name = {_value(t.name)}"]
    if t.description:
        parts[0] += f"\ndescription = {_value(t.description)}"
    for k, p in t.params.items():
        body = [f"about = {_value(p.about)}"]
        if p.default is not None:
            body.append(f"default = {_value(p.default)}")
        parts.append(f"[params.{_key(k)}]\n" + "\n".join(body))
    focus = dict(t.walk.get("focus") or {})
    parts.append("[walk.focus]\n" + "\n".join(f"{_key(k)} = {_value(v)}" for k, v in focus.items()))
    for s in t.walk.get("steps") or []:
        parts.append(
            "[[walk.steps]]\n" + "\n".join(f"{_key(k)} = {_value(v)}" for k, v in s.items())
        )
    return "\n\n".join(parts) + "\n"


def _read(path: Path, builtin: bool) -> WalkTemplate:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise TemplateError(f"{path.name}: not valid TOML: {exc}") from None
    walk = data.get("walk")
    if not isinstance(walk, Mapping):
        raise TemplateError(f"{path.name}: a [walk] table, with a focus and steps")
    raw = data.get("params") or {}
    if not isinstance(raw, Mapping) or not all(isinstance(p, Mapping) for p in raw.values()):
        raise TemplateError(f"{path.name}: params: a table per parameter")
    params = {k: Param(str(p.get("about", "")), p.get("default")) for k, p in raw.items()}
    return WalkTemplate(
        str(data.get("name", path.stem)), walk, str(data.get("description", "")), params, builtin
    )


class TemplateStore:
    """Templates in ``root`` (saved there), then those in ``builtin`` folders (read-only);
    a saved one hides a built-in one of the same slug."""

    def __init__(self, root: str | Path, builtin: Iterable[str | Path] = ()) -> None:
        self.root = Path(root)
        self.builtin = [Path(b) for b in builtin]

    def _files(self) -> dict[str, tuple[Path, bool]]:
        out: dict[str, tuple[Path, bool]] = {}
        for folder, ro in [(self.root, False), *((b, True) for b in self.builtin)]:
            if folder.is_dir():
                for p in sorted(folder.glob("*.toml")):
                    out.setdefault(p.stem, (p, ro))
        return out

    def names(self) -> list[str]:
        return sorted(self._files())

    def load(self, name: str) -> WalkTemplate:
        found = self._files().get(slug(name))
        if found is None:
            raise TemplateError(f"{name}: no such template; templates: {', '.join(self.names())}")
        return _read(*found)

    def templates(self) -> list[WalkTemplate]:
        out = []
        for n in self.names():
            try:
                out.append(self.load(n))
            except TemplateError:
                continue  # a broken file is left out (entries() says why)
        return out

    def fitting(self, schema: Schema | None) -> list[WalkTemplate]:
        """The templates whose walk fits ``schema`` (with their defaults)."""
        out = []
        for t in self.templates():
            try:
                bind(t, schema=schema)
            except TemplateError:
                continue
            out.append(t)
        return out

    def entries(self) -> list[dict[str, Any]]:
        out = []
        for n in self.names():
            try:
                out.append({"file": n, **self.load(n).describe()})
            except (TemplateError, OSError) as exc:
                out.append({"file": n, "error": str(exc)})
        return out

    def save(self, template: WalkTemplate, overwrite: bool = False) -> Path:
        path = self.root / f"{slug(template.name)}.toml"
        if path.exists() and not overwrite:
            raise FileExistsError(f"{path.name}: a template of that name exists")
        self.root.mkdir(parents=True, exist_ok=True)
        path.write_text(_toml(template), encoding="utf-8")
        return path
