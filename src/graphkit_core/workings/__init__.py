"""Workings: the view's own state as an editable graph (decision D32, qt-graphkit).

``Workings`` is what is tuned: the perspective in use (dict form) and the view's settings.
``workings_graph`` draws its presentation chain as nodes, in the order it acts, with a ``Why``
for a node selected in the main view; ``fields`` says what each part offers to tune, with
ranges and choices from the parsers' own limits; ``tune`` makes one checked change and returns
the ``Tuning`` a trail records; ``TuningStore`` keeps named tuning sets. No UI toolkit here: a
workings window (qt-graphkit) only shows the graph and offers the fields as controls.
"""

from graphkit_core.workings.graph import TYPES, Why, rule_label, workings_graph
from graphkit_core.workings.guide import Guidepost, guideposts
from graphkit_core.workings.store import TuningSet, TuningStore
from graphkit_core.workings.tuning import (
    KINDS,
    Field,
    Tuning,
    TuningError,
    Workings,
    fields,
    parse_input,
    rule_fields,
    split,
    tune,
    value_at,
)

__all__ = [
    "KINDS",
    "TYPES",
    "Field",
    "Guidepost",
    "Tuning",
    "TuningError",
    "TuningSet",
    "TuningStore",
    "Why",
    "Workings",
    "fields",
    "guideposts",
    "parse_input",
    "rule_fields",
    "rule_label",
    "split",
    "tune",
    "value_at",
    "workings_graph",
]
