"""Who set what: the desk's attention layers and an MWidget's layout layers, said as values that
know who set them (``components.values``; D88). Neither file format changes: this reads them.

**The desk's attention** has three layers: the person's choice, else a guide's step, else the
rule. In the one set of words: the person's choice is a value set by hand, held until they ask
for the default again ("auto"); a guide's step is set by a script; the rule's is the rule's. An
op can now say who it is by, so a choice an agent made through the layout tools is the agent's,
and the order lets the person change it and a rule leave it. A choice kept from an earlier run
is the person's.

**An MWidget's layout** has three layers: the code (its spec), the shared rules, the person's
own. The code and the shared rules are the rule's (publishing makes a person's layer the rule);
the person's own layer is set by hand, held until they reset it.

**How much of a surface shows, where it stands and its size** are set by the ops; what no op has
set since the start is the rule's (as registered, or as kept).
"""

from __future__ import annotations

from graphkit_core.components import words as W
from graphkit_core.components.values import Value, left_by
from graphkit_core.mwidget.desk import ATTENTION, Desk
from graphkit_core.mwidget.layout import Layout


def attention(desk: Desk, id: str, hovered: str = "") -> Value:
    """A surface's attention now, with who set it and what lets go of it."""
    level = desk.attention(id, hovered)
    if desk.surface(id).attention in ATTENTION:  # what the code calls the person's layer
        return left_by(level, desk.set_by(id, W.ATTENDING) or W.HAND, W.ASKED_AGAIN)
    return Value(level, W.SCRIPT if desk.guide is not None else W.RULE)


def showing(desk: Desk, id: str, held: bool = False) -> Value:
    """How much of a surface or a section shows now (``Desk.level``), with who set it."""
    return left_by(desk.level(id, held), desk.set_by(id, W.SHOWING) or W.RULE, W.ASKED_AGAIN)


def layout(rules: Layout, own: Layout) -> dict[str, Value]:
    """One MWidget's layout, layer over layer as ``layout.effective`` reads it, each field with
    who set it: ``order`` and ``hidden`` whole, ``labels``, ``widths`` and ``away`` item by item
    (``labels.<ref>``). What neither layer sets is the code's, and not listed."""
    out: dict[str, Value] = {}
    for name in ("order", "hidden"):
        mine, shared = getattr(own, name), getattr(rules, name)
        if mine is not None:
            out[name] = Value(tuple(mine), W.HAND, W.ASKED_AGAIN)
        elif shared is not None:
            out[name] = Value(tuple(shared))
    for name in ("labels", "widths", "away"):
        for key, value in getattr(rules, name).items():
            out[f"{name}.{key}"] = Value(value)
        for key, value in getattr(own, name).items():
            out[f"{name}.{key}"] = Value(value, W.HAND, W.ASKED_AGAIN)
    return out
