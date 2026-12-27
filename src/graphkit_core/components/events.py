"""Events in one shape: what happened, in which component, by whom, through what.

The kinds are the term sheet's (``words.EVENTS``): an act (press, key, drag, ...), a request
(asked), the pointer, a component (opened, closed, moved, ...), what is picked, content, a
script, a change of state. An event names a place and someone it is by; it names no outcome.

**A press on a component's own controls** (close, float, shrink) is told as that (``control``), not
as work in the component: told as work, closing a panel would move the work there and let go of
what the person had asked for elsewhere.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from graphkit_core.components import words as W


@dataclass(frozen=True)
class Event:
    what: str  # its kind
    where: str  # the component it happened in
    by: str = W.HAND  # hand, agent, script; rule: the app itself
    through: str = ""  # pointer, wheel, key, voice, clipboard
    control: str = ""  # of an act: the component's own control it was on (close, float, shrink)
    count: str = ""  # of picked: one, none or several
    term: str = ""  # of changed: the standing choice or state that changed

    def __post_init__(self) -> None:
        for word, value, known in (
            ("what", self.what, W.EVENTS),
            ("by", self.by, W.SET_BY),
            ("through", self.through, ("", *W.THROUGH)),
            ("control", self.control, ("", *W.CONTROLS)),
            ("count", self.count, ("", *W.COUNTS)),
        ):
            if value not in known:
                raise ValueError(
                    f"{word}: {value!r} is not one of {', '.join(filter(None, known))}"
                )
        if self.control and self.what not in W.ACTS:
            raise ValueError(f"control: only an act is on a control, not {self.what!r}")
        if (self.what == W.PICKED) != bool(self.count):
            raise ValueError("count: what is picked says how many, and nothing else does")

    @property
    def in_content(self) -> bool:
        """An act in what the component holds, not on its own controls."""
        return self.what in W.ACTS and not self.control


def read(raw: Mapping[str, Any]) -> Event:
    """An event from data, as ``{what: press, in: plan, by: hand, control: close}``."""
    known = {"what", "in", "by", "through", "control", "count", "term"}
    if not isinstance(raw, Mapping) or not {"what", "in"} <= set(raw) or set(raw) - known:
        raise ValueError(f"an event says what and in, and may say {', '.join(sorted(known))}")
    more = {k: str(raw[k]) for k in known - {"what", "in"} if k in raw}
    return Event(str(raw["what"]), str(raw["in"]), **more)
