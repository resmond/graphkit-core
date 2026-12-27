"""The situation: what the engine keeps beside the components' values.

Which component the person works in and how, who leads, how many things are picked in each
component, and from those the **focus window**: the component the person works in, and what says
more about its current thing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from graphkit_core.components import words as W
from graphkit_core.components.describe import Description
from graphkit_core.components.events import Event

HOW_AFTER = {  # what an act of the person says about how they work
    W.PRESS: W.POINTING,
    W.KEY: W.TYPING,
    W.PASTE: W.TYPING,
    W.DRAG: W.DRAGGING,
    W.RELEASE: W.IDLE,
    W.DROP: W.IDLE,
}
LEADS_AFTER = {W.STARTED: W.PLAYING, W.STEP_REACHED: W.PLAYING, W.PAUSED: W.SCRIPT_PAUSED}


@dataclass(frozen=True)
class Situation:
    work: str = ""  # doing.in: the component the person works in
    how: str = W.IDLE  # doing.how: idle, pointing, typing, dragging, picking
    leads: str = W.PERSON  # person, agent, script: playing, script: paused, script: waiting
    picked: Mapping[str, str] = field(default_factory=dict, hash=False)  # component -> how many

    def __post_init__(self) -> None:
        if self.how not in W.HOWS:
            raise ValueError(f"how: {self.how!r} is not one of {', '.join(W.HOWS)}")
        if self.leads not in W.LEADS:
            raise ValueError(f"leads: {self.leads!r} is not one of {', '.join(W.LEADS)}")

    def window(self, components: Mapping[str, Description], of: str | None = None) -> frozenset:
        """The focus window: the component the person works in (or ``of``), and what says more
        about its current thing."""
        centre = self.work if of is None else of
        more = {k for k, c in components.items() if centre in c.details}
        return frozenset({centre, *more} if centre else more)

    def after(self, event: Event) -> Situation:
        """The situation once ``event`` has happened, but for where the work is: that moves by
        an operation, since it depends on what the component declares."""
        how, leads, picked = self.how, self.leads, self.picked
        if event.by == W.HAND and event.in_content and event.what in HOW_AFTER:
            how = HOW_AFTER[event.what]
        if event.what == W.PICKED:
            picked = {**picked, event.where: event.count}
            how = W.PICKING if event.by == W.HAND else how
        if event.what in LEADS_AFTER:
            leads = LEADS_AFTER[event.what]
        elif event.what == W.STOPPED:
            leads = W.PERSON
        return replace(self, how=how, leads=leads, picked=picked)
