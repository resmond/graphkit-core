"""The authoring view's preferences and its cards, as data (qt-graphkit D67, on D63's MWidgets;
Tuning reshaped by D68).

The owner's rulings of 2026-12-18 are the defaults, each with its alternatives kept as a
person's preference:

a. a focus change **moves and changes look, the view gliding along**;
b. pointing shows a **callout beside the node, tied by a cone** (the lens stays a choice);
c. **rich nodes: the cursor only** (others only by rules composing a kind of view);
d. the **overview** (mini-map) and **Tuning** are MWidget cards like Options: each grows and
   shrinks, each person's last state is kept (shrunk stays shrunk), and a preference turns each
   off entirely.

D68 (the unfolding draft): **Tuning** is an unfolding card (``mwidget.unfolding``). Open, it has
the pointing and rich-node choices, the **Node Transition Behaviors** (revelations on or off;
nodes slide or jump; their look on the way or on arrival; the view glides along, after arrival,
or stays put) and the **Revelation Pace**. Its next level, rolled out from the pace's ``…``, is
the **fine tuning**: each step's share of the pace, the focus change's steps (D67's Focus change
card, folded in: one corner for two near things), and the waits and text sizes. Each option is
defined once, here.

The cards are MWidget specs made here (the code layer); a person's values and card states are
kept in their MWidget store, so they last from run to run. ``Preferences.read`` turns the values
into named choices for the view.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from graphkit_core.authoring import focus_change, snuggle
from graphkit_core.authoring.focus_change import GLIDES, LOOKS, NODES, PACE, SHARE_OF
from graphkit_core.authoring.rich import EXAMPLES
from graphkit_core.mwidget import Item, Spec
from graphkit_core.mwidget.unfolding import NEXT_LEVEL, chosen

OPTIONS, TUNING, OVERVIEW = ("authoring-options", "authoring-tuning", "authoring-overview")

POINTING = ("callout beside the node, with a cone", "lens over it")
LABELS = ("noun phrase", "nested phrase", "name · label")
AFTER = ("follow", "stay", "by relationship (follow out, stay in)")
FLOOR = ("0.55", "reading size (tabs 9 pt)")
FRAMES = ("magnifier on the cursor", "the whole query")
CONTRAST = ("strong: near-white on dark", "soft")
OVERVIEW_SIZE = ("small", "large")
CORNER_FILL = ("fill their row", "as wide as their words")
REVELATIONS = ("enabled", "disabled")
TRANSITIONS = "Node Transition Behaviors"
FINE = "Fine tuning: each step's share of the pace"
STEPS_SECTION = "Focus change, step by step"
WAITS = "Waits and text sizes"

# Options: key, label, choices, tip (the default is the first choice: the owner's rulings first)
CHOICES: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    ("labels", "Node labels", LABELS, "What a card says: its noun phrase, nested, or its name"),
    ("after", "After a choice", AFTER, "Whether the cursor follows a step to the new variable"),
    ("floor", "Zoom floor", FLOOR, "How far the view may zoom out and still be read"),
    ("frames", "View frames", FRAMES, "What the view frames after a change"),
    ("per_side", "Tabs a side", tuple(str(n) for n in snuggle.PER_SIDE), "Tabs on a side"),
    ("tab_sizes", "Tab sizes", snuggle.TAB_SIZES, "How wide the tabs of a side are"),
    ("corners", "Corner tabs", CORNER_FILL, "How wide the '+n more' corner tabs are"),
    ("contrast", "Contrast", CONTRAST, "Text on cards, tabs and phantoms"),
    ("overview_size", "Overview size", OVERVIEW_SIZE, "The mini-map, small or large"),
)
# the cards a person may turn off entirely (point d): key, label
SWITCHES = (("overview", "Overview"), ("tuning", "Tuning"))

# Tuning, open: the choices, each defined once with its line of detail
TUNING_CHOICES: tuple[Item, ...] = (
    Item(
        "pointing",
        "Pointing shows",
        "choice",
        tip="What grows from a tab or phantom pointed at",
        choices=POINTING,
        default=0,
        look="ends",
        labels=("Callout beside the node", "Lens over the node"),
        details=(
            "Callout: a note beside the node, tied to it by a cone.",
            "Lens: the node itself is magnified where it stands.",
        ),
    ),
    Item(
        "rich",
        "Rich nodes",
        "choice",
        tip="Which nodes are drawn rich (a rule may add others)",
        choices=tuple(EXAMPLES),
        default=0,
        details=(
            "just the cursor's node is rich; the rest stay compact",
            "the cursor and the node it was reached from",
            "the cursor, its parent and its first child",
        ),
    ),
    Item(
        "revelations",
        "Revelations",
        "choice",
        tip="Whether things travel to their new places, or appear there at once",
        choices=REVELATIONS,
        default=0,
        section=TRANSITIONS,
        look="ends",
        labels=("Revelations active", "Disable animation"),
        details=(
            "On: things travel to their new places, so you can follow them.",
            "Off: things appear in place at once; nothing you can do changes.",
        ),
    ),
    Item(
        "nodes",
        "Nodes",
        "choice",
        choices=NODES,
        default=0,
        section=TRANSITIONS,
        only_when=(("revelations", REVELATIONS[0]),),
        details=(
            "travel from where they were to their new places and sizes",
            'appear in their new places at once, with no travel (was "none (pop)")',
        ),
    ),
    Item(
        "look",
        "Their look",
        "choice",
        choices=LOOKS,
        default=0,
        section=TRANSITIONS,
        only_when=(("revelations", REVELATIONS[0]), ("nodes", NODES[0])),
        details=(
            "the old look fades into the new while they travel",
            "they travel as they were, then the look changes",
        ),
    ),
    Item(
        "glide",
        "The view",
        "choice",
        choices=GLIDES,
        default=0,
        section=TRANSITIONS,
        only_when=(("revelations", REVELATIONS[0]),),
        details=(
            "follows the nodes as they travel, so the new focus ends up framed",
            "waits until the nodes have arrived, then glides to frame them",
            "does not move; you pan to them yourself",
        ),
    ),
    Item(
        "pace",
        "Revelation Pace",
        "slider",
        tip="How long a focus change takes; − and + make it 20 % shorter or longer",
        lo=0,
        hi=2000,
        step=5,
        unit=" ms",
        default=PACE,
        look="pace",
        only_when=(("revelations", REVELATIONS[0]),),
    ),
)
SHARE_TITLES = {
    "travel": "Travel",
    "look": "Change look",
    "fade-in": "Edges and phantoms",
    "glide": "View glides",
}
# Tuning's next level: the other sliders (D67's), key, label, lo, hi, step, unit, default
SLIDERS = (
    ("hover", "Hover wait", 0, 1500, 25, " ms", 250),
    ("grow", "Grow / fade", 0, 1000, 20, " ms", 180),
    ("card", "Card text", 60, 200, 5, "%", 100),
    ("tab", "Tab text", 60, 200, 5, "%", 100),
    ("phantom", "Phantom text", 60, 200, 5, "%", 100),
)


def share_key(step: str) -> str:
    return f"share:{step}"


def tuning_items() -> tuple[Item, ...]:
    shares = tuple(
        Item(
            share_key(step),
            SHARE_TITLES[step],
            "slider",
            tip=f"{SHARE_TITLES[step]}: its share of the pace (1: as paced)",
            lo=0,
            hi=3,
            step=0.05,
            unit="×",
            default=1.0,
            section=FINE,
            level=NEXT_LEVEL,
        )
        for step in SHARE_OF
    )
    steps = Item(
        "steps",
        "Steps",
        "part",
        tip="Each step lights as a change passes it; click a step with a motion to hold the "
        "next change there",
        section=STEPS_SECTION,
        level=NEXT_LEVEL,
    )
    rest = tuple(
        Item(
            k,
            label,
            "slider",
            lo=lo,
            hi=hi,
            step=step,
            unit=unit,
            default=d,
            section=WAITS,
            level=NEXT_LEVEL,
        )
        for k, label, lo, hi, step, unit, d in SLIDERS
    )
    # the Back and Try-a-move row: offered by the host (a move on the graph with these choices)
    tries = (
        Item(
            "back",
            "◀ Back",
            "action",
            tip="Back to the focus before (Alt+Left)",
            section=TRANSITIONS,
        ),
        Item(
            "here",
            "Focus now",
            "status",
            tip="The focus now; Try a move goes to the next one not visited",
            section=TRANSITIONS,
        ),
        Item(
            "try",
            "Try a move ▶",
            "action",
            tip="Play a focus change on the graph with the choices above",
            section=TRANSITIONS,
        ),
    )
    return TUNING_CHOICES[:-1] + tries + TUNING_CHOICES[-1:] + shares + (steps,) + rest


def specs() -> dict[str, Spec]:
    """The authoring view's cards: Options (bottom right), Tuning (bottom left) and the
    Overview (top left)."""
    options = Spec(
        OPTIONS,
        "Options",
        "card",
        "bottom-right",
        tuple(
            Item(k, label, "choice", tip=tip, choices=c, default=0) for k, label, c, tip in CHOICES
        )
        + tuple(
            Item(
                k,
                f"{label} card",
                "toggle",
                tip=f"Off: no {label.lower()} card at all",
                default=True,
            )
            for k, label in SWITCHES
        )
        + (
            Item("undo", "Undo", "action", tip="Take the last choice back (Ctrl+Z)"),
            Item("again", "Start again", "action", tip="Back to the first variable (Ctrl+R)"),
        ),
        ("labels",),
    )
    tuning = Spec(TUNING, "Tuning", "card", "bottom-left", tuning_items(), ("glide", "pace"))
    overview = Spec(
        OVERVIEW,
        "Overview",
        "card",
        "top-left",
        (Item("map", "Map", "part", tip="The whole query; click or drag in it to pan"),),
    )
    return {s.id: s for s in (options, tuning, overview)}


@dataclass(frozen=True)
class Preferences:
    """The person's choices, by name (the defaults are the owner's rulings a-d)."""

    rich: str = "cursor"
    way: str = focus_change.WAY
    glide: str = focus_change.GLIDE
    revelations: bool = True
    pointing: str = POINTING[0]
    labels: str = LABELS[0]
    after: str = AFTER[0]
    floor: str = FLOOR[0]
    frames: str = FRAMES[0]
    per_side: int = snuggle.PER_SIDE[0]
    tab_sizes: str = snuggle.TAB_SIZES[0]
    corners: str = CORNER_FILL[0]
    contrast: str = CONTRAST[0]
    overview_size: str = OVERVIEW_SIZE[0]
    overview: bool = True
    tuning: bool = True
    pace: float = PACE
    shares: Mapping[str, float] | None = None  # step -> its share of the pace
    tune: Mapping[str, float] | None = None  # the other sliders: key -> value (and any of the
    # focus change's times given outright: move, morph, fadein, glide)

    @classmethod
    def read(cls, value: Callable[[str, str], Any]) -> Preferences:
        """From an MWidget store: ``value(mwidget, key)`` (None: not set, the default)."""
        out: dict[str, Any] = {}
        for key, _label, choices, _tip in CHOICES:
            v = value(OPTIONS, key)
            i = int(v) if isinstance(v, int | float) and not isinstance(v, bool) else 0
            name = choices[i] if 0 <= i < len(choices) else choices[0]
            out[key] = int(name) if key == "per_side" else name
        for key, _label in SWITCHES:
            v = value(OPTIONS, key)
            out[key] = True if v is None else bool(v)
        named = {i.key: chosen(i, _index(value(TUNING, i.key))) for i in TUNING_CHOICES[:-1]}
        pace = value(TUNING, "pace")
        shares = {}
        for step in SHARE_OF:
            v = value(TUNING, share_key(step))
            shares[step] = float(v) if isinstance(v, int | float) else 1.0
        tune = {}
        for key, *_rest, default in SLIDERS:
            v = value(TUNING, key)
            tune[key] = float(default if not isinstance(v, int | float) else v)
        return cls(
            **out,
            rich=named["rich"],
            pointing=named["pointing"],
            revelations=named["revelations"] == REVELATIONS[0],
            way=focus_change.way_of(named["nodes"], named["look"]),
            glide=named["glide"],
            pace=float(pace) if isinstance(pace, int | float) else PACE,
            shares=shares,
            tune=tune,
        )

    def tuned(self, key: str) -> float:
        """A time or size: the focus change's from the pace and shares; the others as set; text
        sizes as a factor (100 % -> 1.0)."""
        times = focus_change.tuning_of(self.pace, self.shares)
        if key in times:
            given = (self.tune or {}).get(key)  # a time given outright (a script, a test)
            return float(given) if given is not None else times[key]
        row = next(s for s in SLIDERS if s[0] == key)
        v = (self.tune or {}).get(key, row[-1])
        return v / 100 if row[5] == "%" else v

    def timeline(self, slow: float = 1.0) -> list[focus_change.Phase]:
        """This person's focus change, step by step (one timing model: ``focus_change``)."""
        tune = {k: self.tuned(k) for k, _share in focus_change.SHARE_OF.values()}
        return focus_change.timeline(self.way, self.glide, tune, slow, self.revelations)


def _index(v: Any) -> Any:
    """A kept choice: its index (a bool or a junk value reads as not set)."""
    if isinstance(v, bool) or not isinstance(v, int | float | str):
        return None
    return int(v) if isinstance(v, int | float) else v
