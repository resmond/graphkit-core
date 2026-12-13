"""Live nodes and edges: objects that hold what the source said and what our rules make of it
(D57). The graph model says what there is; this says what follows from it, for a situation
(whom we look from), and works out again only what a change reaches.

    live = LiveGraph(graph)
    live.subscribe(lambda change: ...)          # one call per change, with the nodes it reached
    live.look_from(interest, selected=["a"])
    live.nodes["b"].distance, live.nodes["b"].tier

No host uses it yet; ``perspective.resolve`` answers the same questions afresh each time.
"""

from graphkit_core.live.graph import LiveChange, LiveEdge, LiveGraph, LiveNode
from graphkit_core.live.rules import (
    FIRST_RULES,
    AnyRule,
    Distance,
    Rule,
    RuleError,
    Situation,
    distance,
    rule,
    tier,
)

__all__ = [
    "FIRST_RULES",
    "AnyRule",
    "Distance",
    "LiveChange",
    "LiveEdge",
    "LiveGraph",
    "LiveNode",
    "Rule",
    "RuleError",
    "Situation",
    "distance",
    "rule",
    "tier",
]
