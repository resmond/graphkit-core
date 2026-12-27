"""What a desk's op led to, as events in the one shape (``components.events``; D89, pattern 4).

``events`` compares how much of everything showed before and after: what shows more has opened, what
shows less has closed. What the op itself names is by whoever asked; what followed elsewhere is the
rule's. A place and a size are told for what the op names.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from graphkit_core.components import words as W
from graphkit_core.components.events import Event
from graphkit_core.mwidget.desk import SETS, Desk

TELLS = {W.AT: W.MOVED, W.STANDING: W.MOVED, W.SIZE: W.RESIZED}
QUIET = ("show", "hide", "shrink", "grow")  # their event is that it opened or closed


def shown(desk: Desk) -> dict[str, str]:
    """How much of each surface and section shows now."""
    return {id: desk.level(id) for id in (*(s.id for s in desk.surfaces), *desk.sections)}


def events(op: Mapping[str, Any], was: Mapping[str, str], now: Mapping[str, str]) -> list[Event]:
    by = op.get("by", W.HAND)
    sets = SETS.get(op.get("op", ""), ())
    named = {str(op[arg]) for arg, _ in sets if arg in op}
    out = []
    for id, level in now.items():
        before = was.get(id, W.HIDDEN)
        if level != before:
            what = W.OPENED if W.above(level, before) else W.CLOSED
            out.append(Event(what, id, by if id in named else W.RULE))
    if op.get("op") not in QUIET:
        for arg, term in sets:
            told = Event(TELLS[term], str(op[arg]), by) if term in TELLS and arg in op else None
            if told is not None and told not in out:
                out.append(told)
    return out
