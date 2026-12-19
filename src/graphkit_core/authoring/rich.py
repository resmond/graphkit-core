"""Which nodes of a query are rich (qt-graphkit D67): a channel rules set, the cursor by default.

A **rich node** is drawn large, with its offers snuggled inside its rim; the rest are compact
cards with their noun phrase. Which are rich is the perspective channel ``rich``: a node rule may
set it. Here each variable is a node of its label's type with the properties a rule can match:

- ``role``: ``cursor``, ``parent`` (the cursor's), ``first child`` (the cursor's first) or "";
- ``depth``: steps from the first variable; ``label``: the label it names.

The default (the owner's ruling, 2026-12-18) is **the cursor only**. Other nodes are made rich
only by rules that compose a particular kind of view; the draft's "with its parent" and "with its
parent and first child" are kept as such rules (``EXAMPLES``), not as defaults.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType

from graphkit_core.authoring.query import Query
from graphkit_core.model import Node, NodeType
from graphkit_core.perspective import Rule, loads, node_look

CURSOR_ONLY = """
name = "rich-cursor"
description = "The cursor is the rich node (D67's default)."
[[rules]]
match = { where = { role = "cursor" } }
rich = true
"""
WITH_PARENT = """
name = "rich-cursor-and-parent"
description = "The cursor and its parent are rich: a step read with where it came from."
[[rules]]
match = { where = { role = { in = ["cursor", "parent"] } } }
rich = true
"""
WITH_PARENT_AND_CHILD = """
name = "rich-cursor-parent-and-first-child"
description = "The cursor, its parent and its first child are rich: like a compound clause."
[[rules]]
match = { where = { role = { in = ["cursor", "parent", "first child"] } } }
rich = true
"""


def rules_of(text: str) -> tuple[Rule, ...]:
    """The rules of a perspective written as TOML."""
    return loads(text).rules


DEFAULT: tuple[Rule, ...] = rules_of(CURSOR_ONLY)
# name -> rules: the presets a person may choose (the first is the default)
EXAMPLES: Mapping[str, tuple[Rule, ...]] = MappingProxyType(
    {
        "cursor": DEFAULT,
        "cursor + parent": rules_of(WITH_PARENT),
        "cursor + parent + first child": rules_of(WITH_PARENT_AND_CHILD),
    }
)


def roles(q: Query) -> dict[str, str]:
    """Each variable's role around the cursor."""
    out = {v.name: "" for v in q.vars}
    out[q.cursor] = "cursor"
    parent = q.var(q.cursor).parent
    if parent is not None:
        out[parent] = "parent"
    kids = q.children(q.cursor)
    if kids:
        out[kids[0]] = "first child"
    return out


def facts(q: Query) -> list[Node]:
    """Each variable as a node a rule can match: its label as the type, its role and depth."""
    role = roles(q)
    depth: dict[str, int] = {}
    for v in q.vars:  # parents come before their children
        depth[v.name] = 0 if v.parent is None else depth[v.parent] + 1
    return [
        Node(
            v.name,
            v.label,
            v.name,
            {"role": role[v.name], "depth": depth[v.name], "label": v.label},
        )
        for v in q.vars
    ]


def rich_nodes(q: Query, rules: Sequence[Rule] = DEFAULT) -> list[str]:
    """The rich variables, the cursor first if it is one, then in the query's order."""
    out = [n.id for n in facts(q) if node_look(tuple(rules), n, NodeType(n.type)).rich]
    return sorted(out, key=lambda name: name != q.cursor)
