"""Perspectives: how a graph is shown (decision D25, qt-graphkit ``docs/perspectives.md``).

A perspective is a named, parameterized recipe: rules that set **channels** (a node's form,
colours and opacity; an edge's colour, line style and opacity) on the nodes and edges they match.
It does not depend on the renderer: ``resolve`` turns a perspective and a graph into a
``Looks`` (plain data), and a renderer such as qt-graphkit draws it.

Steps 1-3 of the design: selection, rules and channels; interest tiers measured from a focus
(with depth, scale and desaturation as channels); an arrangement giving each node a world
position (x, y, z) with axes bound to ranks, bands or measures, and a camera with ``project``
for renderers. ``VOCABULARY`` says what exists now, for people and models alike.
"""

from graphkit_core.perspective.arrange import Arrangement, Axis, arrange
from graphkit_core.perspective.camera import VIEWPOINTS, Camera, Projected, project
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
    "VIEWPOINTS",
    "Arrangement",
    "Axis",
    "Camera",
    "Projected",
    "arrange",
    "project",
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
