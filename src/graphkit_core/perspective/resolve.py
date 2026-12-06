"""``resolve``: a perspective and a graph in, every node's and edge's channels out.

The result (``Looks``) is plain data for a renderer. Defaults come from the type registry (a
node type's or edge type's ``style``: ``color``, and for edges ``style``), then the rules apply
in order, later ones overriding earlier ones. Card text is made here, so every renderer shows
the same lines.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from graphkit_core.model import Edge, Graph, Node, TypeRegistry
from graphkit_core.perspective.format import LINE_STYLES, Perspective, Rule

CARD_FIELDS = 4
CARD_VALUE = 48  # characters of a value shown on a card


@dataclass(frozen=True)
class NodeLook:
    form: str = "name"
    lines: tuple[str, ...] = ()  # text below the name: the type (name-type), fields (card)
    color: str | None = None  # None: the renderer's default
    border_color: str | None = None
    text_color: str | None = None
    opacity: float = 1.0


@dataclass(frozen=True)
class EdgeLook:
    color: str | None = None
    style: str = "solid"
    opacity: float = 1.0


@dataclass(frozen=True)
class Looks:
    perspective: str | None
    nodes: Mapping[str, NodeLook] = field(default_factory=dict)
    edges: Mapping[str, EdgeLook] = field(default_factory=dict)


def _one_of(v: Any, actual: str) -> bool:
    return actual == v if isinstance(v, str) else actual in v


def _holds(cond: Any, props: Mapping[str, Any], prop: str) -> bool:
    present = prop in props and props[prop] is not None
    value = props.get(prop)
    if not isinstance(cond, Mapping):
        return present and value == cond
    op, arg = next(iter(cond.items()))
    if op == "exists":
        return present is arg
    if not present:
        return False
    try:
        if op == "in":
            return value in arg
        if op == "prefix":
            return str(value).startswith(str(arg))
        if op == "contains":
            return str(arg) in str(value)
        if op == "ne":
            return value != arg
        if op == "gt":
            return value > arg
        if op == "ge":
            return value >= arg
        if op == "lt":
            return value < arg
        if op == "le":
            return value <= arg
    except TypeError:  # comparing a number with text: no match
        return False
    return False


def _where(conds: Mapping[str, Any] | None, props: Mapping[str, Any]) -> bool:
    return all(_holds(c, props, p) for p, c in (conds or {}).items())


def _node_matches(rule: Rule, node: Node, selected: set[str]) -> bool:
    m = rule.match
    if "type" in m and not _one_of(m["type"], node.type):
        return False
    if "id" in m and not _one_of(m["id"], node.id):
        return False
    if "selected" in m and (node.id in selected) != m["selected"]:
        return False
    return _where(m.get("where"), node.properties)


def _edge_matches(rule: Rule, edge: Edge) -> bool:
    return _one_of(rule.match["edge"], edge.type) and _where(
        rule.match.get("where"), edge.properties
    )


def _short(v: Any) -> str:
    s = " ".join(str(v).split())
    return s if len(s) <= CARD_VALUE else s[: CARD_VALUE - 1] + "…"


def _lines(look: NodeLook, fields: list[str] | None, node: Node, title: str) -> tuple[str, ...]:
    if look.form == "name-type":
        return (title,)
    if look.form == "card":
        names = fields if fields is not None else list(node.properties)[:CARD_FIELDS]
        return tuple(f"{k}: {_short(node.properties[k])}" for k in names if k in node.properties)
    return ()


def resolve(
    perspective: Perspective | None,
    graph: Graph,
    types: TypeRegistry | None = None,
    selected: Iterable[str] = (),
) -> Looks:
    """Every node's and edge's look under ``perspective`` (None: the types' defaults only)."""
    types = types or TypeRegistry()
    rules = perspective.rules if perspective else ()
    chosen = set(selected)
    nodes: dict[str, NodeLook] = {}
    for node in graph.nodes.values():
        t = types.node_type(node.type)
        look = NodeLook(color=t.style.get("color"))
        fields: list[str] | None = None
        for rule in rules:
            if rule.kind == "node" and _node_matches(rule, node, chosen):
                ch = dict(rule.set)
                if "fields" in ch:
                    fields = list(ch.pop("fields"))
                look = replace(look, **ch)
        nodes[node.id] = replace(look, lines=_lines(look, fields, node, t.title))
    edges: dict[str, EdgeLook] = {}
    for edge in graph.edges.values():
        t = types.edge_type(edge.type)
        style = t.style.get("style")
        look = EdgeLook(
            color=t.style.get("color"), style=style if style in LINE_STYLES else "solid"
        )
        for rule in rules:
            if rule.kind == "edge" and _edge_matches(rule, edge):
                look = replace(look, **rule.set)
        ends = [nodes[n].opacity for n in (edge.source, edge.target) if n in nodes]
        edges[edge.id] = replace(look, opacity=min([look.opacity, *ends]))
    return Looks(perspective.name if perspective else None, nodes, edges)
