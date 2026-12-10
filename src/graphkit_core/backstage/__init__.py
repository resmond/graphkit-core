"""Backstage: the view's own state as an editable graph (decision D32, qt-graphkit).

``Backstage`` is what is tuned: the perspective in use (dict form) and the view's settings.
``backstage_graph`` draws its presentation chain as nodes, in the order it acts, with a ``Why``
for a node selected in the main view; ``fields`` says what each part offers to tune, with
ranges and choices from the parsers' own limits; ``tune`` makes one checked change and returns
the ``Tuning`` a trail records; ``TuningStore`` keeps named tuning sets. No UI toolkit here: a
backstage window (qt-graphkit) only shows the graph and offers the fields as controls.
"""

from graphkit_core.backstage.graph import TYPES, EdgeWhy, Why, backstage_graph, rule_label
from graphkit_core.backstage.guide import Guidepost, guideposts
from graphkit_core.backstage.layout import STAGING, STAGING_TITLE, Placed, backstage_layout
from graphkit_core.backstage.store import TuningSet, TuningStore
from graphkit_core.backstage.templates import (
    Param,
    TemplateError,
    TemplateStore,
    WalkTemplate,
    bind,
    template_from,
)
from graphkit_core.backstage.trace import (
    TRACE_TYPES,
    Stop,
    Trace,
    trace,
    trace_graph,
    trace_parts,
    trace_posts,
)
from graphkit_core.backstage.tuning import (
    KINDS,
    Backstage,
    Field,
    Tuning,
    TuningError,
    fields,
    parse_input,
    rule_fields,
    split,
    tune,
    value_at,
)

__all__ = [
    "KINDS",
    "STAGING",
    "STAGING_TITLE",
    "TRACE_TYPES",
    "TYPES",
    "Placed",
    "backstage_layout",
    "EdgeWhy",
    "Field",
    "Param",
    "TemplateError",
    "TemplateStore",
    "WalkTemplate",
    "bind",
    "template_from",
    "Guidepost",
    "Tuning",
    "TuningError",
    "TuningSet",
    "TuningStore",
    "Why",
    "Backstage",
    "fields",
    "guideposts",
    "parse_input",
    "rule_fields",
    "rule_label",
    "Stop",
    "Trace",
    "split",
    "trace",
    "trace_graph",
    "trace_parts",
    "trace_posts",
    "tune",
    "value_at",
    "backstage_graph",
]
