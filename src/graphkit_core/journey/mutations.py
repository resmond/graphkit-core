"""Mutations (D30, experimental): changes of what is in view, offered on a selected node.

A host shows the mutations a node offers as buttons around it; choosing one shows the node's
neighbourhood another way: what it uses, what calls it, its pathways, what it holds. Each is a
perspective (often a pose or a nest) with parameters filled from the node.

    [[mutations]]
    name = "called-by"
    label = "Called by"
    tip = "Who calls into it, by kind of call"
    match = { type = "Component", where = { kind = "bundled" } }   # which nodes offer it
                                    # (where also sees the node's id and label)
    requires = { where = { used_by = { gt = 0 } }, why = "Nothing calls it" }  # else greyed
    perspective = "perspectives/called-by.toml"   # relative to this file, or a saved name
    params = { focus = "{id}", library = "{key}", name = "{label}" }

In ``params`` (and anywhere in their values), ``{id}`` is the node's id, ``{key}`` its id
without the type in front, ``{label}`` its label and ``{prop:name}`` one of its properties;
a string that is only a placeholder keeps the value's type.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.model import Node
from graphkit_core.perspective.resolve import holds

KEYS = ("name", "label", "tip", "match", "requires", "perspective", "params")
MATCH = ("type", "where")
REQUIRES = ("where", "why")
_PLACE = re.compile(r"\{(id|key|label|prop:[\w.-]+)\}")


class MutationError(ValueError):
    pass


@dataclass(frozen=True)
class Mutation:
    name: str
    label: str
    perspective: str
    tip: str = ""
    types: tuple[str, ...] = ()  # empty: any type
    where: Mapping[str, Any] = field(default_factory=dict)
    requires: Mapping[str, Any] = field(default_factory=dict)
    why: str = ""
    params: Mapping[str, Any] = field(default_factory=dict)

    def offered_on(self, node: Node) -> bool:
        return (not self.types or node.type in self.types) and holds(self.where, _facts(node))

    def available_on(self, node: Node) -> bool:
        return holds(self.requires, _facts(node))


def _facts(node: Node) -> dict[str, Any]:
    """What ``where`` sees: the node's properties, and its ``id`` and ``label`` unless it has
    properties of those names."""
    return {"id": node.id, "label": node.label, **node.properties}


@dataclass(frozen=True)
class Offer:
    mutation: Mutation
    available: bool
    why: str = ""


@dataclass(frozen=True)
class Mutations:
    mutations: tuple[Mutation, ...]
    path: Path | None = None

    def offered(self, node: Node) -> list[Offer]:
        """The mutations ``node`` offers, in the file's order; unavailable ones say why."""
        out = []
        for m in self.mutations:
            if m.offered_on(node):
                ok = m.available_on(node)
                out.append(Offer(m, ok, "" if ok else m.why))
        return out

    def get(self, name: str) -> Mutation:
        for m in self.mutations:
            if m.name == name:
                return m
        raise KeyError(f"no mutation {name!r}; has {[m.name for m in self.mutations]}")


def _fill(value: Any, node: Node) -> Any:
    def one(token: str) -> Any:
        if token == "id":
            return node.id
        if token == "key":
            return node.id.partition(":")[2] or node.id
        if token == "label":
            return node.label
        return node.properties.get(token[5:], "")

    if isinstance(value, str):
        whole = _PLACE.fullmatch(value)
        if whole:
            return one(whole[1])
        return _PLACE.sub(lambda m: str(one(m[1])), value)
    if isinstance(value, Mapping):
        return {k: _fill(v, node) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_fill(v, node) for v in value]
    return value


def bind(mutation: Mutation, node: Node) -> dict[str, Any]:
    """The perspective's parameters for ``node``."""
    return {k: _fill(v, node) for k, v in mutation.params.items()}


def _table(where: str, v: Any, keys: tuple[str, ...]) -> Mapping[str, Any]:
    if not isinstance(v, Mapping):
        raise MutationError(f"{where}: a table with {', '.join(keys)}")
    unknown = sorted(set(v) - set(keys))
    if unknown:
        raise MutationError(f"{where}: unknown {unknown}; keys: {', '.join(keys)}")
    return v


def _mutation(where: str, d: Any, base: Path | None) -> Mutation:
    d = _table(where, d, KEYS)
    for k in ("name", "label", "perspective"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            raise MutationError(f"{where}.{k}: required text")
    match = _table(f"{where}.match", d.get("match", {}), MATCH)
    types = match.get("type", [])
    types = [types] if isinstance(types, str) else types
    if not isinstance(types, list) or not all(isinstance(t, str) for t in types):
        raise MutationError(f"{where}.match.type: a type, or a list of them")
    req = _table(f"{where}.requires", d.get("requires", {}), REQUIRES)
    for w, v in (
        (f"{where}.match.where", match.get("where", {})),
        (f"{where}.requires.where", req.get("where", {})),
    ):
        if not isinstance(v, Mapping):
            raise MutationError(f"{w}: a table of conditions")
    params = d.get("params", {})
    if not isinstance(params, Mapping):
        raise MutationError(f"{where}.params: a table")
    perspective = d["perspective"].strip()
    if perspective.endswith(".toml") and base is not None:
        perspective = str((base / perspective).resolve())
    return Mutation(
        d["name"].strip(),
        d["label"].strip(),
        perspective,
        str(d.get("tip", "")),
        tuple(types),
        dict(match.get("where", {})),
        dict(req.get("where", {})),
        str(req.get("why", "")),
        dict(params),
    )


def parse_mutations(
    data: Mapping[str, Any], base: Path | None = None, where: str = ""
) -> Mutations:
    w = where or "mutations"
    unknown = sorted(set(data) - {"mutations"})
    if unknown:
        raise MutationError(f"{w}: unknown keys {unknown}; a file holds [[mutations]]")
    raw = data.get("mutations")
    if not isinstance(raw, list) or not raw:
        raise MutationError(f"{w}: at least one [[mutations]]")
    ms = tuple(_mutation(f"{w}: mutations[{i}]", d, base) for i, d in enumerate(raw))
    names = [m.name for m in ms]
    if len(names) != len(set(names)):
        raise MutationError(f"{w}: a mutation name is used twice: {names}")
    return Mutations(ms)


def load_mutations(path: str | Path) -> Mutations:
    p = Path(path)
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise MutationError(f"{p.name}: {exc}") from exc
    return Mutations(parse_mutations(data, p.resolve().parent, p.name).mutations, p.resolve())
