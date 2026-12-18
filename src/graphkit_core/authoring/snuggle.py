"""Where offers snuggle into a rich node (qt-graphkit D67): sides, corners, tab sizes.

Offers stand as **tabs** inside the node's **rim** (the owner: "the only way to go - inside"): the
node's own space takes them in, and edges end on the rim at a **port** beside each tab. Each side
holds one kind of offer, at most ``per_side`` tabs; the rest wait behind the corner next to their
side ("+7 more"). The bottom-left corner holds the **if any** switch of the clause that brought the
variable in. Which side means what is data (``SIDES``), a first guess open to change.

Tab sizes (the owner's point a, 2026-12-15): by default the tabs of the left and right columns
share one width (their widest), and those of the top and bottom rows another; words are
left-aligned. Corner tabs fill their row out to the side columns ("never waste space").
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType

from graphkit_core.authoring.query import Offer

SIDE_NAMES = ("right", "left", "top", "bottom")
CORNERS = ("top-right", "top-left", "bottom-right", "bottom-left")
IF_ANY = "bottom-left"
# side -> the offers it holds: "out" steps, "in" steps, "flags", "values" (filters with a value)
SIDES: Mapping[str, str] = MappingProxyType(
    {"right": "out", "left": "in", "top": "flags", "bottom": "values"}
)
# a side's overflow -> the corner it waits behind
OVERFLOW: Mapping[str, str] = MappingProxyType(
    {"right": "top-right", "left": "top-left", "top": "bottom-right", "bottom": "bottom-right"}
)
PER_SIDE = (3, 5, 8)
TAB_SIZES = ("a column shares its widest", "each tab its own")
TAB_PAD = 24.0  # room around a tab's words


def group(o: Offer) -> str:
    if o.step is not None:
        return o.step.direction
    return "flags" if o.flag else "values"


def snuggle(
    offers: Sequence[Offer], per_side: int = 3, sides: Mapping[str, str] = SIDES
) -> dict[str, list[Offer]]:
    """Each side's tabs and each corner's waiting offers (the if-any corner is the host's)."""
    out: dict[str, list[Offer]] = {k: [] for k in (*SIDE_NAMES, *CORNERS)}
    for side in SIDE_NAMES:
        mine = [o for o in offers if group(o) == sides.get(side)]
        out[side] = mine[:per_side]
        out[OVERFLOW[side]] += mine[per_side:]
    return out


def tab_widths(
    words: Mapping[str, Sequence[float]], rule: str = TAB_SIZES[0], pad: float = TAB_PAD
) -> dict[str, list[float]]:
    """Each side's tab widths from its words' widths: shared by column (left with right, top
    with bottom, each pair its widest) or each tab its own."""
    if rule == TAB_SIZES[1]:
        return {s: [w + pad for w in ws] for s, ws in words.items()}
    out = {}
    for pair in (("left", "right"), ("top", "bottom")):
        widest = max((w for s in pair for w in words.get(s, ())), default=16.0) + pad
        for s in pair:
            out[s] = [widest] * len(words.get(s, ()))
    return out


def more(n: int) -> str:
    return f"+{n} more"
