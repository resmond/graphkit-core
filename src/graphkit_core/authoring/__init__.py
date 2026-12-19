"""Authoring a query on the schema by choosing offers from a cursor (qt-graphkit D67), no Qt.

- ``terrain``: the probed schema (D35) read as offers: steps per target label, filters;
- ``query``: the query being authored: chosen variables, clauses and filters; the cursor and
  its offer set; undo and start again; its Cypher, its sentence and noun phrases; recipes;
- ``words``: verbs, plurals and short counts;
- ``rich``: which nodes are rich, a perspective channel; the cursor only by default;
- ``snuggle``: which offers stand on which side of a rich node, and tab sizes;
- ``looks``: the outline of a label's nodes (Mermaid-like);
- ``focus_change``: a focus change as named steps, their motions and times;
- ``preferences``: the person's choices (the owner's defaults a-d) and the view's MWidget cards;
  Tuning is an unfolding card (D68), the Focus change card folded into its fine tuning;
- ``moves``: trying a move and going back (a trail of foci), and who stays, leaves and comes.

The drawing is qt-graphkit's (``widgets.authoring``); the layout and framing are
``graphkit_core.model.packed`` and ``framing`` (D62). First tried in the authoring-meld draft.
"""

from graphkit_core.authoring.focus_change import (
    GLIDES,
    HOLDABLE,
    STAYS,
    STEPS,
    WAYS,
    Phase,
    arrival,
    busy_ms,
    motion,
    timeline,
    tuning_of,
    view_moves,
    way_of,
)
from graphkit_core.authoring.looks import FAMILIES, outline_of
from graphkit_core.authoring.moves import Move, Trail, move, neighbours, next_stop, try_move
from graphkit_core.authoring.preferences import Preferences, specs
from graphkit_core.authoring.query import (
    Clause,
    Filter,
    Offer,
    Query,
    Snapshot,
    Var,
    build,
    find,
)
from graphkit_core.authoring.rich import EXAMPLES, rich_nodes, roles
from graphkit_core.authoring.snuggle import CORNERS, IF_ANY, SIDES, snuggle, tab_widths
from graphkit_core.authoring.terrain import Prop, Step, Terrain
from graphkit_core.authoring.words import plural, plural_verb, short, verb

__all__ = [
    "CORNERS",
    "EXAMPLES",
    "FAMILIES",
    "GLIDES",
    "HOLDABLE",
    "IF_ANY",
    "SIDES",
    "STAYS",
    "STEPS",
    "WAYS",
    "Clause",
    "Filter",
    "Move",
    "Offer",
    "Phase",
    "Preferences",
    "Prop",
    "Query",
    "Snapshot",
    "Step",
    "Terrain",
    "Trail",
    "Var",
    "arrival",
    "build",
    "busy_ms",
    "find",
    "motion",
    "move",
    "neighbours",
    "next_stop",
    "outline_of",
    "plural",
    "plural_verb",
    "rich_nodes",
    "roles",
    "short",
    "snuggle",
    "specs",
    "tab_widths",
    "timeline",
    "try_move",
    "tuning_of",
    "verb",
    "view_moves",
    "way_of",
]
