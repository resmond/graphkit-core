"""The engine that arranges components: it answers an event with verbs for the host.

It knows the components by what they declare (``describe``), keeps the situation and every
value with who set it (``values``), and runs a list of operations (``operations``), none of
which names a component. The answer to an event says, for each verb, which operation gave it,
and what must be said because a change was not made.

How an answer comes about:

1. the situation takes in the event (how the person works, who leads, what is picked);
2. every operation whose kinds of event include this one says what it asks for, all from the
   state as it was before the event;
3. each thing asked is carried out in turn, by the order in ``values``: what the event itself
   asked is set by whoever the event is by, what follows from it by the rule (from the person's
   own act, also over what a script or an agent set); a change that may not be made is said, not
   dropped; saying again what is so is always let through;
4. when the work moves, what the person had asked for elsewhere "until the work moves on" lets go.

The engine draws nothing and asks no clock. A host carries the verbs out in its own words
(``levels.word_for``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any

from graphkit_core.components import words as W
from graphkit_core.components.describe import Description
from graphkit_core.components.described import Components
from graphkit_core.components.events import Event
from graphkit_core.components.operations import OPERATIONS, Give, Now, Operation
from graphkit_core.components.situation import Situation
from graphkit_core.components.values import PAUSED, Values, left_by, refusal

STARTS_WELL = "starts_well"  # what the engine itself gives at the start (the harvest's rule 7)


@dataclass(frozen=True)
class Verb:
    """One thing for the host to do, and the operation that gave it."""

    verb: str
    target: str
    to: Any = ""
    op: str = ""

    def __str__(self) -> str:
        return f"{self.op}: {self.verb} {self.target}" + (f" {self.to}" if self.to != "" else "")


@dataclass(frozen=True)
class Said:
    """What must be said because a change was not made: it was refused (``why``: who holds the
    value, or that the script is paused), or something waits for its place."""

    sign: str  # refused, waiting
    target: str
    why: str = ""
    asked: Verb | None = None  # what was asked and not done

    def words(self, title: str = "") -> str:
        """One quiet line for the person; ``title``: what the component is called."""
        name = title or self.target
        if self.sign == W.WAITING:
            return f"{name} has something waiting: its place is in use"
        if self.why == PAUSED:
            return f"{name} is left as it is: {PAUSED}"
        return f"{name} stays as {'you' if self.why == W.HAND else f'the {self.why}'} set it"


@dataclass(frozen=True)
class Answer:
    """What an event leads to: the verbs to carry out, where the work is (when an operation
    placed it, else ""), and what must be said."""

    verbs: tuple[Verb, ...] = ()
    said: tuple[Said, ...] = ()
    work: str = ""

    def __bool__(self) -> bool:
        return bool(self.verbs or self.said or self.work)

    def why(self) -> list[str]:
        """One line per thing given: which operation, and whether it was let through."""
        done = [str(v) for v in self.verbs]
        refused = [
            f"{s.asked} - refused" + (f": {PAUSED}" if s.why == PAUSED else f", set by {s.why}")
            for s in self.said
            if s.asked
        ]
        waits = [f"{s.target}: {s.sign}" for s in self.said if not s.asked]
        return [*done, *refused, *waits]


class Engine:
    def __init__(
        self,
        components: Mapping[str, Description],
        start_in: str = "",
        operations: Iterable[Operation] = OPERATIONS,
    ) -> None:
        self.operations = tuple(operations)
        self.start_in = start_in
        self.situation = Situation()
        self.values = Values()
        self.describe(components)

    def describe(self, components: Mapping[str, Description]) -> None:
        """The components there are now. A changed description holds from the next event on; one
        that cannot be read (``DescribeError``) changes nothing."""
        described = Components(components)
        if self.start_in and self.start_in not in described:
            raise ValueError(f"start in: there is no component {self.start_in!r}")
        self.components = described

    # ---- what the host asks
    def begin(self) -> Answer:
        """The start: the work is where it starts, and each component is at the level it starts
        at (one that names none is left as it is)."""
        self.situation, self.values = Situation(), Values()
        gives = [(STARTS_WELL, Give(W.WORK, self.start_in))] if self.start_in else []
        gives += [
            (STARTS_WELL, Give(W.SHOW, k, c.starts)) for k, c in self.components.items() if c.starts
        ]
        return self._carry_out(gives, W.RULE, start=True)

    def tell(self, event: Event) -> Answer:
        """What is to be done now that ``event`` has happened. Nothing, for an event in a
        component there is not."""
        if event.where not in self.components:
            return Answer()
        self.situation = self.situation.after(event)
        now = Now(
            self.components,
            self.situation,
            MappingProxyType(self.values.of(W.SHOWING)),
            MappingProxyType(self.values.of(W.STANDING)),
            MappingProxyType(self.values.of(W.AT)),
        )
        gives = []
        for op in self.operations:
            if event.what not in op.when:
                continue
            for give in op.work(event, now):
                if give.verb not in op.gives:
                    raise ValueError(f"{op.name} gives {give.verb!r}, which it does not say")
                gives.append((op.name, give))
        return self._carry_out(gives, event.by)

    def put(self, component: str, term: str, value: Any, by: str = W.RULE, until: str = "") -> None:
        """The host says what a term of a component stands at now and who set it: it was changed
        through the component's own door, or is as kept from before. Set by the person, it holds
        until they change it, unless ``until`` says what else lets go of it."""
        if term not in W.TERMS:
            raise ValueError(f"term: {term!r} is not one of {', '.join(W.TERMS)}")
        self.values.put(component, term, left_by(value, by, until or W.ASKED_AGAIN))

    def release(self, until: str, component: str | None = None, term: str | None = None) -> list:
        """What the person set lets go, because the host saw what releases it: the activity
        ended (a draft was saved or dropped), it was let go (a pin taken out), or the person
        asked for the default again. Returns the (component, term) released."""
        return self.values.release(until, component, term)

    def showing(self) -> dict[str, str]:
        """How much of each component shows now."""
        return {k: v.value for k, v in self.values.of(W.SHOWING).items()}

    # ---- for a host that tries things out: the state, to take and to put back
    @property
    def state(self) -> tuple[Situation, Values]:
        return self.situation, self.values.copy()

    @state.setter
    def state(self, kept: tuple[Situation, Values]) -> None:
        self.situation, self.values = kept[0], kept[1].copy()

    # ---- how it is carried out
    def _carry_out(self, gives: list[tuple[str, Give]], by: str, start: bool = False) -> Answer:
        verbs: list[Verb] = []
        said: list[Said] = []
        work = ""
        for op, give in gives:
            asked = Verb(give.verb, give.target, give.to, op)
            if give.verb == W.WORK:
                work = self._move_work(give.target)
            elif give.verb == W.SAY:
                said.append(Said(str(give.to), give.target))
            elif give.verb in W.SETS:
                who = by if give.asked else W.RULE
                done, why = self._set(give, who, start, follows=by)
                if done is not None:
                    verbs.append(replace(asked, to=done))
                elif why:
                    said.append(Said(W.REFUSED, give.target, why, asked))
            else:
                verbs.append(asked)  # a verb that sets nothing the engine keeps
        return Answer(tuple(verbs), tuple(said), work)

    def _move_work(self, to: str) -> str:
        if to != self.situation.work:  # the work moves on: what was asked for elsewhere lets go
            top = self.components.top
            self.values.release(W.WORK_MOVES_ON, but=lambda c: top(c) == to)
            self.situation = replace(self.situation, work=to)
        return to

    def _set(self, give: Give, who: str, start: bool, follows: str) -> tuple[Any, str]:
        """Set the term the verb sets, if ``who`` may: what it stands at now (None: nothing was
        asked of the host), and why not if it was refused."""
        term, c = W.SETS[give.verb], self.components[give.target]
        to = c.nearest(give.to) if term == W.SHOWING else give.to
        was = self.values.get(give.target, term)
        why = refusal(was, who, self.situation.leads, follows)
        if why and (was is None or was.value != to):
            return None, why
        if term == W.SHOWING and len(c.shows) == 1 and not start:
            return None, ""  # one level: there is nothing to ask of it
        if not why:
            self.values.put(give.target, term, left_by(to, who, give.until))
        return to, ""
