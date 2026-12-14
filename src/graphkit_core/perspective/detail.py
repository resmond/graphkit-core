"""How much detail nodes show for the room they have (experimental).

A view is laid out first with its nodes as they are, then the scale is worked out at which the
whole layout fits the room it is shown in. Two policies follow from that scale:

- **Roll out.** When few nodes would be shown much larger than needed, each shows more: its
  properties, as a card. The room is used for detail rather than for large type.
- **Compact, to a floor.** When many nodes are shown, they go back to their names. They are
  never made smaller than that: a presentation view keeps its names readable, and the view
  zooms out to show everything instead.

``rolled_out`` answers whether to show the detail, with a margin between rolling out and
rolling back so that a view does not switch back and forth.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from graphkit_core.model import brief

MAX_VALUE = 40  # characters of a property's value on a card line


@dataclass(frozen=True)
class Detail:
    roll_out_scale: float = 1.3  # names alone would fit this much larger: show more
    keep_scale: float = 0.9  # cards stay while they fit at least this large
    max_nodes: int = 24  # more nodes than this: names only
    fields: int = 5  # property lines on a rolled-out card


def rolled_out(policy: Detail, count: int, fit_scale: float, now: bool) -> bool:
    """Whether ``count`` nodes show their detail, given the scale at which the layout fits
    the room (``fit_scale``, measured with the detail shown when ``now``, else without)."""
    if count == 0 or count > policy.max_nodes:
        return False
    if now:
        return fit_scale >= policy.keep_scale
    return fit_scale >= policy.roll_out_scale


def detail_lines(properties: Mapping[str, Any], fields: int) -> tuple[str, ...]:
    """A card's lines: the first ``fields`` properties, ``name: value``, long values cut."""
    out = []
    for key, value in list(properties.items())[:fields]:
        text = str(brief(value))
        if len(text) > MAX_VALUE:
            text = text[: MAX_VALUE - 1] + "…"
        out.append(f"{key}: {text}")
    return tuple(out)
