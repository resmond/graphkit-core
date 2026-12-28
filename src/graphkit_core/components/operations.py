"""The first operations of the engine that arranges components.

An operation answers an event with what it asks for. It says ``when`` it applies (the kinds of
event), what it ``needs`` (the words of a description it reads, and ``showing``: how much of each
component shows now), what it ``uses`` of the situation, and what it ``gives`` (verbs), as
``live.rules`` does for how nodes look. It reads the event, what the components declare and the
situation, and nothing else: **no operation names a component**, so a component the operations
were not written for is arranged by what it declares.

What an operation gives is either what the event itself **asked** (it is then set by whoever the
event is by, and what the person asked of a place one works in holds ``until`` something lets go
of it) or what **follows** from the event (set by the rule, with no hold). Whether a change is
made is not the operation's business: the engine goes by who set the value that stands
(``values``).

``rule``: the recurring rule of the first harvest the operation carries out.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.components import words as W
from graphkit_core.components.described import Components
from graphkit_core.components.events import Event
from graphkit_core.components.situation import Situation
from graphkit_core.components.values import Value


@dataclass(frozen=True)
class Give:
    """One thing an operation asks for: a verb for a component. ``asked``: it is what the event
    itself asked, not what followed from it. ``until``: what lets go of it, when the person
    asked it."""

    verb: str
    target: str
    to: Any = ""
    asked: bool = False
    until: str = ""


@dataclass(frozen=True)
class Now:
    """What an operation may read beside the event."""

    components: Components
    situation: Situation
    showing: Mapping[str, Value]  # how much of each component shows, and who set that
    # how each stands now and where, when the host has said so (``Engine.put``); else as declared
    standing: Mapping[str, Value] = field(default_factory=dict)
    at: Mapping[str, Value] = field(default_factory=dict)


@dataclass(frozen=True)
class Operation:
    name: str
    work: Callable[[Event, Now], list[Give]]
    when: tuple[str, ...]
    needs: tuple[str, ...]
    uses: tuple[str, ...]
    gives: tuple[str, ...]
    rule: int

    @property
    def says(self) -> str:
        """In words, what it does."""
        return " ".join((self.work.__doc__ or "").split())


def operation(
    when: tuple[str, ...],
    needs: tuple[str, ...],
    gives: tuple[str, ...],
    rule: int,
    uses: tuple[str, ...] = (),
) -> Callable[[Callable[[Event, Now], list[Give]]], Operation]:
    """Make a function of an event and what holds now the operation of its name."""
    return lambda work: Operation(work.__name__, work, when, needs, uses, gives, rule)


@operation(when=(*W.WORK_ACTS, W.ASKED), needs=("holds_work", "owns"), gives=(W.WORK,), rule=2)
def the_work_moves(e: Event, now: Now) -> list[Give]:
    """The work is where the person acts or what they ask for, if that is a place one works in."""
    if e.by != W.HAND or not (e.what == W.ASKED or e.in_content):
        return []
    top = now.components.top(e.where)
    return [Give(W.WORK, top)] if now.components[top].holds_work else []


def _place(name: str, now: Now) -> str:
    """Where a component stands now, if that is a place for one ("": it is not). What is docked
    shares its side with the others docked there; of one whose standing the host has not said,
    the place it declares counts, as a place for one."""
    stands = now.standing.get(name)
    if stands is not None and stands.value == W.DOCKED:
        return ""
    at = now.at.get(name)
    return str(at.value) if at is not None else now.components[name].at


@operation(
    when=(*W.WORK_ACTS, W.ASKED, W.ARRIVED),
    needs=("owns", "holds_work", "lets_go", "opens_on", "at", "standing", "showing"),
    gives=(W.SHOW, W.SAY),
    rule=3,
)
def opens_what_is_needed(e: Event, now: Now) -> list[Give]:
    """What the person acts in or what is asked for is open, and so is what holds it; asked by
    the person of a place one works in, it holds. What only arrives opens a component that opens
    on arrival, unless its place is taken by what the person set: then it says that it waits."""
    all_ = now.components
    if e.what == W.ASKED:
        works = e.by == W.HAND and all_[all_.top(e.where)].holds_work
        chain = (*reversed(all_.holders(e.where)), e.where)
        return [
            Give(W.SHOW, k, W.OPEN, True, _release(all_[k].lets_go) if works else "") for k in chain
        ]
    if e.what == W.ARRIVED:
        if W.ON_ARRIVAL not in all_[e.where].opens_on:
            return []  # it does not open for what arrives: ``says_what_waits``
        here = _place(e.where, now)
        taken = here and any(
            k != e.where
            and _place(k, now) == here
            and (shown := now.showing.get(k)) is not None
            and shown.held
            and not W.above(W.OPEN, shown.value)
            for k in all_
        )
        if taken:
            return [Give(W.SAY, e.where, W.WAITING)]
        return [Give(W.SHOW, e.where, W.OPEN, asked=True)]
    return [Give(W.SHOW, e.where, W.OPEN)] if e.in_content and e.by == W.HAND else []


def _release(lets_go: bool) -> str:
    return W.WORK_MOVES_ON if lets_go else W.ASKED_AGAIN


@operation(when=(W.CLOSED,), needs=("shows",), gives=(W.SHOW,), rule=16)
def keeps_a_way_back(e: Event, now: Now) -> list[Give]:
    """What is closed goes to the least it can show and still be there, and closed by the person
    it stays so until they ask for it again."""
    level = now.components[e.where].closed
    return [Give(W.SHOW, e.where, level, True, W.ASKED_AGAIN if e.by == W.HAND else "")]


@operation(when=(W.PICKED,), needs=("details", "shows"), uses=("work",), gives=(W.SHOW,), rule=10)
def details_follow(e: Event, now: Now) -> list[Give]:
    """What says more about the current thing is open while exactly one thing is picked, where
    the person works."""
    if now.situation.work != e.where:
        return []
    return [
        Give(W.SHOW, k, W.OPEN if e.count == W.ONE else c.lowest)
        for k, c in now.components.items()
        if e.where in c.details
    ]


@operation(
    when=W.WORK_ACTS, needs=("wants_room", "details", "owns", "shows"), gives=(W.SHOW,), rule=19
)
def gives_way(e: Event, now: Now) -> list[Give]:
    """When the person works in a component that wants room, the others outside its focus
    window go to the least they can show and still be there."""
    all_ = now.components
    if not (e.in_content and e.by == W.HAND and all_[e.where].wants_room):
        return []
    window = now.situation.window(all_, of=e.where)
    return [
        Give(W.SHOW, k, c.standing_low)
        for k, c in all_.items()
        if k not in window and all_.holder(k) is None and W.above(W.OPEN, c.standing_low)
    ]


@operation(
    when=(W.ASKED,),
    needs=("at", "standing", "holds_work", "owns", "shows"),
    gives=(W.SHOW,),
    rule=22,
)
def one_at_a_time(e: Event, now: Now) -> list[Give]:
    """When a component one works in is asked for, what else stands at its place goes to its
    lowest level. One that is only read displaces nothing, and what is docked shares its side."""
    all_ = now.components
    top = all_.top(e.where)
    here = _place(top, now)
    if not here or not all_[top].holds_work:
        return []
    return [
        Give(W.SHOW, k, c.lowest)
        for k, c in all_.items()
        if k != top and _place(k, now) == here and all_.holder(k) is None
    ]


@operation(
    when=(W.ARRIVED, W.OPENED), needs=("opens_on", "showing"), gives=(W.SAY, W.CLEAR), rule=1
)
def says_what_waits(e: Event, now: Now) -> list[Give]:
    """What arrives in a component that does not open on arrival and is not open waits there,
    and that is said; once the component is opened, nothing waits any more."""
    if e.what == W.OPENED:
        return [Give(W.CLEAR, e.where)]
    shown = now.showing.get(e.where)
    is_open = shown is not None and not W.above(W.OPEN, shown.value)
    if is_open or W.ON_ARRIVAL in now.components[e.where].opens_on:
        return []
    return [Give(W.SAY, e.where, W.WAITING)]


OPERATIONS: tuple[Operation, ...] = (  # in the order they run
    the_work_moves,
    opens_what_is_needed,
    keeps_a_way_back,
    details_follow,
    gives_way,
    one_at_a_time,
    says_what_waits,
)
# What a host of desk panels runs today (qt-graphkit D90). Not yet, each with why: a desk panel's
# way back is its button, and its small form is one the person picks (``keeps_a_way_back``);
# the room maker shares out the room over the graph by its own plan (``gives_way``; D43), and
# no desk panel opens for what is picked elsewhere (``details_follow``): a later cut.
ON_A_DESK: tuple[Operation, ...] = (
    the_work_moves,
    opens_what_is_needed,
    one_at_a_time,
    says_what_waits,
)
