"""Every spread of the speaking box and of what a step refers to (no Qt; units 6 and 7): what a
person can choose about them. The rule modules declare none: they take the value as an argument.

Each pick of the live reviews has one of three ends (settled 2026-12-30):

- **Open** (``OPEN``): still being found out, and asked in rounds: the pace, and the two
  distances. The person chooses which one to adjust, in the menu of the box (its "⋯"; ``MENU``):
  it folds out of the box and stays from step to step. A guide script names the ones a step is
  about (``options = ["pace"]``), and no longer folds them out by itself (after the live reviews,
  2026-12-31). An option says what it does, and not only a value and a unit: "0.75 inch above or
  below", "33% quicker" than the pace it began with (``paced``).
- **A person's setting** (``OF_THE_BOX``): kept, and reached from the box's own options (Ctrl +
  right-click on it): how it moves, where its line ends, what its small form shows, and the look.
  The scriptpath in the main window has two of its own (``OF_THE_SCRIPTPATH``): what it does while
  it is in the way (``see_through.DEPTH``), and the same look. A step can no longer offer these.
- **Fixed** (``FIXED``): no spread any more. The value is a named constant beside its rule:
  ``lines.START``, ``lines.SPAN``, ``forms.SIZE``, ``see_through.BLUR``.

A host gives ``ALL`` to ``options.Choices`` and keeps the picks. ``not_open`` says why a step may
not offer a name, so that a script which does is refused when it is read.
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.mwidget.design import PATH_CHOICES, PATH_LOOK
from graphkit_core.options.rounds import Spread
from graphkit_core.see_through import DEPTH
from graphkit_core.speaking_box.forms import BOTH, ONLY_BARS, ONLY_FACE
from graphkit_core.speaking_box.lines import ARROW, BALL, BRACKET, FITS
from graphkit_core.speaking_box.travel import AHEAD, FADE, GLIDE, PACES, SMALL

A_FIXED_ONE, A_PERSONS = "fixed", "a person's setting"  # why a step may not offer a pick


def _inches(name: str, title: str, first: str, some: Sequence[float], where: str) -> Spread:
    says = tuple((f"{n:g}", f"{n:g} inch {where}") for n in some)
    return Spread(name, title, says, first, ladder=True)


def paced(key: str, first: str) -> str:
    """A pace as a person reads it: against the one it began with."""
    time, began = float(key), float(first)
    if time == began:
        return "as it began"
    if time < began:
        return f"{round(100 * (1 - time / began))}% quicker"
    longer = time / began
    return f"{round(100 * (longer - 1))}% slower" if longer < 2 else f"{longer:.1f} times as long"


# ---- open: still asked in rounds, when a step names it
PACE = Spread(
    "pace",
    "How long it takes",
    tuple((key, paced(key, "0.45")) for key in PACES),
    "0.45",
    ladder=True,
)
ACROSS = _inches(
    "across",
    "How far to the side",
    "1.5",
    (0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3),
    "to the side",
)
DOWN = _inches(
    "down",
    "How far above or below",
    "0.75",
    (0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5),
    "above or below",
)
OPEN = (PACE, ACROSS, DOWN)
MENU = "⋯"  # the button of the box that opens its menu: what the person can adjust here
MENU_TIP = "What you can adjust here"
ASKED_HERE = "asked at this step"  # beside a pick in the menu that the step is about
ZONES = "Show quiet zones"  # in the menu: the free room the box looks for, drawn over the window

# ---- a person's settings: of the box, and the look that it shares with the scriptpath
WAY = Spread(
    "way",
    "How it moves",
    (
        (GLIDE, "Glides"),
        (SMALL, "Small on its way"),
        (AHEAD, "Line first"),
        (FADE, "Fades out and in"),
    ),
    AHEAD,
    asked=False,
)
END = Spread(
    "end",
    "Where the line ends",
    ((BRACKET, "Bracket"), (ARROW, "Arrow"), (BALL, "Ball"), (FITS, "As it fits")),
    BRACKET,
    asked=False,
)
SHOWS = Spread(
    "small-shows",
    "What the small form shows",
    ((BOTH, "Face and bars"), (ONLY_FACE, "Face only"), (ONLY_BARS, "Bars only")),
    BOTH,
    asked=False,
)
LOOK = Spread("look", "The look of the card and the box", PATH_CHOICES, PATH_LOOK, asked=False)
OF_THE_BOX = (WAY, END, SHOWS, LOOK)
OF_THE_SCRIPTPATH = (DEPTH, LOOK)

# ---- fixed: what these names were, for a script that still offers one
FIXED = ("start", "bracket", "small-size", "blur")

ALL = (*OPEN, *OF_THE_BOX, DEPTH)

# ---- how a pick is seen, by the spread's name
LINES = frozenset((END.name,))  # at once, in the lines: nothing moves under the hand that picks
FORMS = frozenset((SHOWS.name,))  # in the small form
OFFS = frozenset((ACROSS.name, DOWN.name))  # in how far the box stands
TOURS = FORMS | OFFS | {PACE.name, WAY.name}  # only as the box goes: "Show me" shows it


def not_open(name: str) -> str:
    """Why a step of a script may not offer the pick of this name: it is fixed, or a person's
    setting ("": it may, or the name is none of these and the host says whether it has it)."""
    if name in FIXED:
        return A_FIXED_ONE
    return A_PERSONS if any(s.name == name and not s.asked for s in ALL) else ""


__all__ = [
    "ACROSS",
    "ALL",
    "ASKED_HERE",
    "DOWN",
    "END",
    "FIXED",
    "FORMS",
    "LINES",
    "LOOK",
    "MENU",
    "MENU_TIP",
    "OFFS",
    "OF_THE_BOX",
    "OF_THE_SCRIPTPATH",
    "OPEN",
    "PACE",
    "SHOWS",
    "TOURS",
    "WAY",
    "ZONES",
    "not_open",
    "paced",
]
