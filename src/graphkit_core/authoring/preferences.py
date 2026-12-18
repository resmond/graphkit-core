"""The authoring view's preferences and its cards, as data (qt-graphkit D67, on D63's MWidgets).

The owner's rulings of 2026-12-18 are the defaults, each with its alternatives kept as a
person's preference:

a. a focus change **moves and changes look, the view gliding along**;
b. pointing shows a **callout beside the node, tied by a cone** (the lens stays a choice);
c. **rich nodes: the cursor only** (others only by rules composing a kind of view);
d. the **overview** (mini-map), **Tuning** and **Focus change** are MWidget cards like Options:
   each grows and shrinks, each person's last state is kept (shrunk stays shrunk), and a
   preference turns each off entirely.

The cards are MWidget specs made here (the code layer); a person's values and card states are
kept in their MWidget store, so they last from run to run. ``Preferences.read`` turns the values
into named choices for the view.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from graphkit_core.authoring import focus_change, snuggle
from graphkit_core.authoring.rich import EXAMPLES
from graphkit_core.mwidget import Item, Spec

OPTIONS, TUNING, FOCUS_CHANGE, OVERVIEW = (
    "authoring-options",
    "authoring-tuning",
    "authoring-focus-change",
    "authoring-overview",
)

POINTING = ("callout beside the node, with a cone", "lens over it")
LABELS = ("noun phrase", "nested phrase", "name · label")
AFTER = ("follow", "stay", "by relationship (follow out, stay in)")
FLOOR = ("0.55", "reading size (tabs 9 pt)")
FRAMES = ("magnifier on the cursor", "the whole query")
CONTRAST = ("strong: near-white on dark", "soft")
OVERVIEW_SIZE = ("small", "large")
CORNER_FILL = ("fill their row", "as wide as their words")

# key, label, choices, tip (the default is the first choice: the owner's rulings come first)
CHOICES: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    ("rich", "Rich nodes", tuple(EXAMPLES), "Which nodes are drawn rich (a rule may add others)"),
    ("way", "Moving to a node", focus_change.WAYS, "How the nodes move when the cursor moves"),
    ("glide", "View glides", focus_change.GLIDES, "Whether the view glides along or after"),
    ("pointing", "Pointing shows", POINTING, "What grows from a tab or phantom pointed at"),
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
SWITCHES = (
    ("overview", "Overview"),
    ("tuning", "Tuning"),
    ("focus_change", "Focus change"),
)
# key, label, lo, hi, step, unit, default (the draft's first feel, tuned by eye later)
SLIDERS = (
    ("move", "Move", 0, 3000, 50, " ms", 800),
    ("morph", "Change look", 0, 2000, 50, " ms", 400),
    ("fadein", "Fade in", 0, 1500, 25, " ms", 250),
    ("glide", "Glide", 0, 3000, 50, " ms", 900),
    ("hover", "Hover wait", 0, 1500, 25, " ms", 250),
    ("grow", "Grow / fade", 0, 1000, 20, " ms", 180),
    ("card", "Card text", 60, 200, 5, "%", 100),
    ("tab", "Tab text", 60, 200, 5, "%", 100),
    ("phantom", "Phantom text", 60, 200, 5, "%", 100),
)


def specs() -> dict[str, Spec]:
    """The authoring view's cards: Options (bottom right), Tuning (bottom left), Focus change
    (top right) and the Overview (top left)."""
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
        ("rich", "way"),
    )
    tuning = Spec(
        TUNING,
        "Tuning",
        "card",
        "bottom-left",
        tuple(
            Item(k, label, "slider", lo=lo, hi=hi, step=step, unit=unit, default=default)
            for k, label, lo, hi, step, unit, default in SLIDERS
        ),
        ("move", "glide"),
    )
    steps = Spec(
        FOCUS_CHANGE,
        "Focus change, step by step",
        "card",
        "top-right",
        (
            Item(
                "steps",
                "Steps",
                "part",
                tip="Each step lights as a change passes it; click a "
                "step with a motion to hold the next change there",
            ),
        ),
    )
    overview = Spec(
        OVERVIEW,
        "Overview",
        "card",
        "top-left",
        (Item("map", "Map", "part", tip="The whole query; click or drag in it to pan"),),
    )
    return {s.id: s for s in (options, tuning, steps, overview)}


@dataclass(frozen=True)
class Preferences:
    """The person's choices, by name (the defaults are the owner's rulings a-d)."""

    rich: str = "cursor"
    way: str = focus_change.WAY
    glide: str = focus_change.GLIDE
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
    focus_change: bool = True
    tune: Mapping[str, float] | None = None  # slider key -> value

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
        tune = {}
        for key, *_rest, default in SLIDERS:
            v = value(TUNING, key)
            tune[key] = float(default if v is None else v)
        return cls(**out, tune=tune)

    def tuned(self, key: str) -> float:
        """A slider's value; text sizes as a factor (100 % -> 1.0)."""
        default = next(s[-1] for s in SLIDERS if s[0] == key)
        v = (self.tune or {}).get(key, default)
        unit = next(s[5] for s in SLIDERS if s[0] == key)
        return v / 100 if unit == "%" else v
