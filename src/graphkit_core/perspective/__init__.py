"""Perspectives: how a graph is shown (decision D25, qt-graphkit ``docs/perspectives.md``).

A perspective is a named, parameterized recipe: rules that set **channels** (a node's form,
colours and opacity; an edge's colour, line style and opacity) on the nodes and edges they match.
It does not depend on the renderer: ``resolve`` turns a perspective and a graph into a
``Looks`` (plain data), and a renderer such as qt-graphkit draws it.

Step 1 of the design covers selection, rules and channels. Interest tiers, arrangement and the
camera come in later steps; ``VOCABULARY`` says what exists now, for people and models alike.
"""

from graphkit_core.perspective.format import (
    EDGE_CHANNELS,
    FORMS,
    LINE_STYLES,
    NODE_CHANNELS,
    VOCABULARY,
    Perspective,
    PerspectiveError,
    Rule,
    Selection,
    load,
    loads,
    parse,
)
from graphkit_core.perspective.resolve import EdgeLook, Looks, NodeLook, resolve

__all__ = [
    "EDGE_CHANNELS",
    "FORMS",
    "LINE_STYLES",
    "NODE_CHANNELS",
    "VOCABULARY",
    "EdgeLook",
    "Looks",
    "NodeLook",
    "Perspective",
    "PerspectiveError",
    "Rule",
    "Selection",
    "load",
    "loads",
    "parse",
    "resolve",
]
