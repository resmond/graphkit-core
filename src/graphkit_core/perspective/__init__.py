"""Perspectives: how a graph is shown (decision D25, qt-graphkit ``docs/perspectives.md``).

A perspective is a named, parameterized recipe: rules that set **channels** (a node's form,
colours and opacity; an edge's colour, line style and opacity) on the nodes and edges they match.
It does not depend on the renderer: ``resolve`` turns a perspective and a graph into a
``Looks`` (plain data), and a renderer such as qt-graphkit draws it.

Steps 1-3 of the design: selection, rules and channels; interest tiers measured from a focus
(with depth, scale and desaturation as channels); an arrangement giving each node a world
position (x, y, z) with axes bound to ranks, bands or measures, and a camera with ``project``
for renderers. D65: rule sets, one per intent, with composite rules (``compose_rules``)
that present a set of nodes as one. Step 4: a perspective written back to TOML (``to_dict``,
``dumps``), saved perspectives (``PerspectiveStore``) and the trail of a session's steps
(``Trail``); the tools that use them are in ``graphkit_core.graph_tools``. ``VOCABULARY`` says
what exists now, for people and models alike.
"""

from graphkit_core.perspective.arrange import Arrangement, Axis, Label, arrange, labelled
from graphkit_core.perspective.camera import (
    VIEWPOINTS,
    Camera,
    Projected,
    end_on_opacity,
    foreshortening,
    project,
)
from graphkit_core.perspective.compose_rules import (
    Applied,
    CompositeRule,
    CompositeRuleError,
    NearMiss,
    Outcome,
    composed,
    show_in,
)
from graphkit_core.perspective.detail import Detail, detail_lines, rolled_out
from graphkit_core.perspective.format import (
    ATTACHES,
    EDGE_CHANNELS,
    ENTRIES,
    FORMS,
    LAYERS,
    LINE_STYLES,
    NODE_CHANNELS,
    OUTLINES,
    TIERS,
    VOCABULARY,
    Interest,
    Perspective,
    PerspectiveError,
    Rule,
    RuleSet,
    Selection,
    load,
    loads,
    parse,
)
from graphkit_core.perspective.resolve import (
    EdgeLook,
    Looks,
    NodeLook,
    Row,
    arranged_looks,
    distances,
    edge_look,
    focus_of,
    node_look,
    resolve,
    tier_of,
)
from graphkit_core.perspective.settings import SettingsError, ViewSettings, parse_settings
from graphkit_core.perspective.store import PerspectiveStore
from graphkit_core.perspective.trail import Step, Trail
from graphkit_core.perspective.write import camera_dict, dumps, to_dict

__all__ = [
    "Applied",
    "CompositeRule",
    "CompositeRuleError",
    "LAYERS",
    "NearMiss",
    "ATTACHES",
    "ENTRIES",
    "OUTLINES",
    "Outcome",
    "Row",
    "RuleSet",
    "composed",
    "show_in",
    "arranged_looks",
    "edge_look",
    "focus_of",
    "node_look",
    "tier_of",
    "Detail",
    "SettingsError",
    "ViewSettings",
    "parse_settings",
    "detail_lines",
    "rolled_out",
    "VIEWPOINTS",
    "Arrangement",
    "Axis",
    "Camera",
    "Label",
    "PerspectiveStore",
    "Projected",
    "Step",
    "Trail",
    "camera_dict",
    "dumps",
    "to_dict",
    "arrange",
    "end_on_opacity",
    "foreshortening",
    "labelled",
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
