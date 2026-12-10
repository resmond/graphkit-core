"""The schema graph and probes (qt-graphkit D35), with no UI.

``Schema`` is what a source holds, counted: its labels (nodes, properties and how each property
can be used) and its steps (from a label, along a relationship type, in a direction), each with
its fan-out and cardinality class. ``probe_graph`` and ``probe_cypher`` make one; a source that
can be probed has ``probe()``. ``SchemaStore`` caches it per source, project and revision.
``Schema.to_graph`` draws it, for the backstage window to build walks on. A ``Walk`` is a
query as a route from a focus, step by step, checked against the schema (``walk``).
"""

from graphkit_core.schema.classes import (
    CATEGORICAL_MAX,
    CLASSES,
    FEW_MAX,
    MANY_MAX,
    PROPERTY_KINDS,
    FanOut,
    classify,
    property_kind,
)
from graphkit_core.schema.model import LabelStats, PropertyStats, Schema, StepStats
from graphkit_core.schema.probe import SAMPLE, probe_cypher, probe_graph, quote
from graphkit_core.schema.store import SchemaStore
from graphkit_core.schema.walk import (
    CAP,
    FOCUS_LIMIT,
    Focus,
    Step,
    Walk,
    WalkError,
    parse_walk,
    ring_labels,
    run_walk,
    step_options,
    walk_cypher,
    walk_note,
)

__all__ = [
    "CAP",
    "FOCUS_LIMIT",
    "Focus",
    "Step",
    "Walk",
    "WalkError",
    "parse_walk",
    "ring_labels",
    "run_walk",
    "step_options",
    "walk_cypher",
    "walk_note",
    "CATEGORICAL_MAX",
    "CLASSES",
    "FEW_MAX",
    "MANY_MAX",
    "PROPERTY_KINDS",
    "SAMPLE",
    "FanOut",
    "LabelStats",
    "PropertyStats",
    "Schema",
    "SchemaStore",
    "StepStats",
    "classify",
    "probe_cypher",
    "probe_graph",
    "property_kind",
    "quote",
]
