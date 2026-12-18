"""A focus change as named steps, with their motions and times (qt-graphkit D67).

When the cursor moves (a choice, a move, an undo), the change is shown rather than popped (the
owner, 2026-12-15: "it needs to visually move from where it was over appreciable time"). It goes
through named **steps**; some have a **motion**, and a step with a motion can be **held**: the
next change stops at its start until the person goes on.

The **way** a node moves, and whether the view **glides along** with it or after it, are the
person's choice. The default (the owner's ruling, 2026-12-18): **move and change look, the view
gliding along**. This module says what happens when; the drawing is qt-graphkit's.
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
GLIDES = ("along", "after arrival")
WAY, GLIDE = WAYS[0], GLIDES[0]  # the owner's default (2026-12-18)

TUNING: Mapping[str, float] = {"move": 800, "morph": 400, "fadein": 250, "glide": 900}


def motion(step: str, way: str = WAY, glide: str = GLIDE) -> str:
    """The name of the motion ``step`` does, as now chosen ("-": none)."""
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
    way: str = WAY, glide: str = GLIDE, tuning: Mapping[str, float] = TUNING, slow: float = 1.0
) -> list[Phase]:
    """When each step with a motion runs; the steps without one are reached at once (before
    travel) or on arrival. ``slow`` stretches every time (1: as tuned)."""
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
