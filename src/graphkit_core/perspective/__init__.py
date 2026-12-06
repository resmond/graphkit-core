"""Perspectives: how a graph is shown (decision D25, qt-graphkit ``docs/perspectives.md``).

A perspective is a named, parameterized recipe: rules that set **channels** (a node's form,
colours and opacity; an edge's colour, line style and opacity) on the nodes and edges they match.
It does not depend on the renderer: ``resolve`` turns a perspective and a graph into a
``Looks`` (plain data), and a renderer such as qt-graphkit draws it.

Steps 1-2 of the design: selection, rules and channels, and interest tiers measured from a
focus (with depth, scale and desaturation as channels). Arrangement and the camera come later;
``VOCABULARY`` says what exists now, for people and models alike.
"""

from graphkit_core.perspective.format import (
    EDGE_CHANNELS,
    FORMS,
    LINE_STYLES,
    NODE_CHANNELS,
    TIERS,
    VOCABULARY,
    Interest,
    Perspective,
    PerspectiveError,
    Rule,
    Selection,
    load,
    loads,
    parse,
)
from graphkit_core.perspective.resolve import EdgeLook, Looks, NodeLook, distances, resolve

__all__ = [
    "EDGE_CHANNELS",
    "FORMS",
    "LINE_STYLES",
    "NODE_CHANNELS",
    "TIERS",
    "VOCABULARY",
    "EdgeLook",
    "Interest",
    "Looks",
    "NodeLook",
    "Perspective",
    "PerspectiveError",
    "Rule",
    "Selection",
    "load",
    "loads",
    "distances",
    "parse",
    "resolve",
]
