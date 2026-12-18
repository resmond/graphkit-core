"""A focus change as named steps, with their motions and times (qt-graphkit D67).

When the cursor moves (a choice, a move, an undo), the change is shown rather than popped (the
owner, 2026-12-15: "it needs to visually move from where it was over appreciable time"). It goes
through named **steps**; some have a **motion**, and a step with a motion can be **held**: the
next change stops at its start until the person goes on.

The **way** a node moves, and whether the view **glides along** with it or after it, are the
person's choice. The default (the owner's ruling, 2026-12-18): **move and change look, the view
gliding along**. This module says what happens when; the drawing is qt-graphkit's.

D68 (the unfolding draft's Tuning, folded in): the choices are made as the **Node Transition
Behaviors** - revelations on or off (off: everything is in place at once), nodes slide or jump
(``way_of``), their look changes on the way or on arrival, the view glides along, after arrival,
or **stays put** - and the times come from one **Revelation Pace** with each step's **share** of
it (``tuning_of``). One timing model: this module's ``timeline``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

# key, title, the tuning value its time is (None: no time of its own), what happens in it
STEPS: tuple[tuple[str, str, str | None, str], ...] = (
    (
        "selected",
        "Selected",
        None,
        "a node or an offer is clicked; the query and the cursor change",
    ),
    ("pictured", "Pictured", None, "every node is pictured as it looks now, where it stands now"),
    (
        "laid-out",
        "Laid out",
        None,
        "the new layout is worked out and drawn, hidden; pictured again",
    ),
    ("travel", "Travel", "move", "the pictures travel from the old places and sizes to the new"),
    ("look", "Change look", "morph", "the old look fades into the new (on the way, or on arrival)"),
    ("arrived", "Arrived", None, "the real nodes take the pictures' places"),
    ("fade-in", "Edges and phantoms", "fadein", "edges and phantoms fade in"),
    ("glide", "View glides", "glide", "the view glides to its next frame"),
    ("done", "Done", None, "nothing moves until the next click"),
)
KEYS = tuple(k for k, *_ in STEPS)
HOLDABLE = ("travel", "look", "fade-in", "glide")  # steps with a motion, held at their start

# the way nodes move (the first is the default); and the view
WAYS = ("move and change look", "move, then change look on arrival", "none (pop)")
GLIDES = ("glides along", "glides after arrival", "stays put")
WAY, GLIDE = WAYS[0], GLIDES[0]  # the owner's default (2026-12-18)
STAYS = GLIDES[2]  # the view does not move: the person pans (D68; not in D67)

TUNING: Mapping[str, float] = {"move": 800, "morph": 400, "fadein": 250, "glide": 900}

# D68: one pace, and each timed step's share of it (fine tuning); the shares of the look and of
# the edges are of half and of 0.4 of the pace, as the draft had them
PACE = 600.0
SHARE_OF: Mapping[str, tuple[str, float]] = {
    "travel": ("move", 1.0),
    "look": ("morph", 0.5),
    "fade-in": ("fadein", 0.4),
    "glide": ("glide", 1.0),
}
NODES, LOOKS = ("slide", "jump"), ("on the way", "on arrival")


def way_of(nodes: str, look: str) -> str:
    """The way, from how nodes get there (slide or jump) and when their look changes."""
    if nodes == NODES[1]:
        return WAYS[2]
    return WAYS[1] if look == LOOKS[1] else WAYS[0]


def tuning_of(pace: float, shares: Mapping[str, float] | None = None) -> dict[str, float]:
    """The step times from the pace and each step's share of it (1: as paced)."""
    shares = shares or {}
    return {
        tune: round(pace * k * float(shares.get(step, 1.0)), 3)
        for step, (tune, k) in SHARE_OF.items()
    }


def motion(step: str, way: str = WAY, glide: str = GLIDE) -> str:
    """The name of the motion ``step`` does, as now chosen ("-": none)."""
    if step == "glide" and glide == STAYS:
        return "none: the view stays put; pan to the new focus yourself"
    if way == WAYS[2]:
        return {
            "travel": "none (pop)",
            "look": "swap at once",
            "glide": "glide after the pop, ease in-out cubic",
        }.get(step, "-")
    along = glide == GLIDES[0]
    return {
        "selected": "click (at once)",
        "pictured": "a picture of each node (at once)",
        "laid-out": "packed tree, rich first (hidden)",
        "travel": "slide and resize, ease in-out cubic",
        "look": "cross-fade on arrival" if way == WAYS[1] else "cross-fade while travelling",
        "arrived": "pictures swapped for the nodes",
        "fade-in": "at once (the view is moving)" if along else "fade in, linear",
        "glide": ("glide along with the travel" if along else "glide after arrival")
        + ", ease in-out cubic, zoom even to the eye",
        "done": "rest",
    }[step]


@dataclass(frozen=True)
class Phase:
    """A step's motion: from ``start`` to ``end`` ms after the change began."""

    step: str
    start: float
    end: float


def timeline(
    way: str = WAY,
    glide: str = GLIDE,
    tuning: Mapping[str, float] = TUNING,
    slow: float = 1.0,
    animated: bool = True,
) -> list[Phase]:
    """When each step with a motion runs; the steps without one are reached at once (before
    travel) or on arrival. ``slow`` stretches every time (1: as tuned). Not ``animated``
    (revelations disabled): everything at once. The view staying put: no glide."""
    if not animated:
        return [Phase(k, 0, 0) for k in ("travel", "look", "fade-in", "glide")]
    phases = _timeline(way, glide, tuning, slow)
    if glide == STAYS:
        phases = [Phase("glide", 0, 0) if p.step == "glide" else p for p in phases]
    return phases


def view_moves(glide: str) -> bool:
    """Whether the view moves to frame a change (not when it stays put)."""
    return glide != STAYS


def _timeline(way: str, glide: str, tuning: Mapping[str, float], slow: float) -> list[Phase]:
    t = {**TUNING, **tuning}
    if way == WAYS[2]:
        return [
            Phase("travel", 0, 0),
            Phase("look", 0, 0),
            Phase("fade-in", 0, 0),
            Phase("glide", 0, t["glide"] * slow),
        ]
    move = t["move"] * slow
    if way == WAYS[1]:
        look = Phase("look", move, move + t["morph"] * slow)
    else:
        look = Phase("look", 0, move)
    arrived = max(move, look.end)
    if glide == GLIDES[0]:
        return [
            Phase("travel", 0, move),
            look,
            Phase("fade-in", arrived, arrived),
            Phase("glide", 0, t["glide"] * slow),
        ]
    fade = Phase("fade-in", arrived, arrived + t["fadein"] * slow)
    return [
        Phase("travel", 0, move),
        look,
        fade,
        Phase("glide", fade.end, fade.end + t["glide"] * slow),
    ]


def arrival(phases: list[Phase]) -> float:
    """When the nodes have arrived (travel and the change of look are over)."""
    return max((p.end for p in phases if p.step in ("travel", "look")), default=0.0)


def busy_ms(phases: list[Phase]) -> float:
    """How long the whole change takes."""
    return max((p.end for p in phases), default=0.0)
