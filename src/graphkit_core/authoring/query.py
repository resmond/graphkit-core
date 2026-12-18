"""A query authored by choosing offers from a cursor (qt-graphkit D67; the authoring-meld draft).

A query is a set of **chosen** variables, clauses and filters. A variable **names** a label. The
**cursor** is one chosen variable; the **offer set** is what the schema allows next from it: a step
to a new variable (an *offered* element), or a filter on one of its properties. Choosing an offer
adds its clause or filter; a step's new variable becomes the cursor. Every change can be undone;
*start again* goes back to the first variable alone.

The query writes its Cypher and its sentence (one statement per clause, subject - predicate -
object) at every step, and a **noun phrase** for each variable: what it means in this query
("f2: Functions that call f"), or nested, every reference spelled out back to the start.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from graphkit_core.authoring.terrain import Prop, Step, Terrain
from graphkit_core.authoring.words import IN_A_PHRASE, plural, plural_verb, short, verb


@dataclass(frozen=True)
class Var:
    name: str
    label: str
    parent: str | None = None  # the variable it was reached from (None: the first)


@dataclass(frozen=True)
class Clause:
    """``(a)-[:rel]->(b)``; ``new`` is the one of ``a`` and ``b`` the clause brought in."""

    a: str
    rel: str
    b: str
    new: str
    optional: bool = False  # OPTIONAL MATCH: "if any"


@dataclass(frozen=True)
class Filter:
    var: str
    prop: str
    flag: bool  # written bare (``c.def``) rather than ``c.qname = $qname``
    yes: bool = True  # a flag can be asked for false too


@dataclass(frozen=True)
class Offer:
    """What may be added at a chosen variable ``at``: a ``step`` or a ``filter``."""

    kind: str  # "step" or "filter"
    at: str
    step: Step | None = None
    prop: Prop | None = None

    @property
    def count(self) -> int:
        if self.step is not None:
            return self.step.count
        assert self.prop is not None
        return self.prop.present

    @property
    def flag(self) -> bool:
        return self.prop is not None and self.prop.flag

    def text(self, with_var: bool = True) -> str:
        """The offer as words: "f is called by a Function", "c whose qname is $qname"."""
        who = f"{self.at} " if with_var else ""
        if self.step is not None:
            s = self.step
            return f"{who}{verb(s.rel, s.direction == 'in')} a {s.target}"
        assert self.prop is not None
        p = self.prop
        return f"{who}is {p.name}" if p.flag else f"{who}whose {p.name} is ${p.name}"

    def tab(self) -> str:
        """The short words on a tab: "is called by Function · 157k", "is def", "qname = $qname"."""
        if self.step is not None:
            s = self.step
            return f"{verb(s.rel, s.direction == 'in')} {s.target} · {short(s.count)}"
        assert self.prop is not None
        p = self.prop
        return f"is {p.name}" if p.flag else f"{p.name} = ${p.name}"


@dataclass(frozen=True)
class Snapshot:
    vars: tuple[Var, ...]
    clauses: tuple[Clause, ...]
    filters: tuple[Filter, ...]
    cursor: str


@dataclass
class Query:
    terrain: Terrain
    vars: list[Var] = field(default_factory=list)
    clauses: list[Clause] = field(default_factory=list)
    filters: list[Filter] = field(default_factory=list)
    cursor: str = ""
    history: list[Snapshot] = field(default_factory=list)

    @classmethod
    def start(cls, terrain: Terrain, label: str) -> Query:
        if label not in terrain.counts:
            raise KeyError(f"no label {label!r} in the schema")
        q = cls(terrain)
        q.vars = [Var(q._fresh(label), label)]
        q.cursor = q.vars[0].name
        return q

    # ---- reading -------------------------------------------------------------------------
    def var(self, name: str) -> Var:
        for v in self.vars:
            if v.name == name:
                return v
        raise KeyError(name)

    def label_of(self, name: str) -> str:
        return self.var(name).label

    def children(self, name: str) -> list[str]:
        return [v.name for v in self.vars if v.parent == name]

    def tree(self) -> dict[str, list[str]]:
        """Each variable's children, in the order they were chosen (for the packed layout)."""
        return {v.name: self.children(v.name) for v in self.vars}

    def clause_of(self, name: str) -> Clause | None:
        """The clause that brought ``name`` in (None for the first variable)."""
        return next((c for c in self.clauses if c.new == name), None)

    def snapshot(self) -> Snapshot:
        return Snapshot(tuple(self.vars), tuple(self.clauses), tuple(self.filters), self.cursor)

    def copy(self) -> Query:
        q = Query(self.terrain, list(self.vars), list(self.clauses), list(self.filters))
        q.cursor = self.cursor
        q.history = list(self.history)
        return q

    def _fresh(self, label: str) -> str:
        """A name for a new variable of ``label``: its initial (c, f); a second of a label
        numbers on from the first (f2); another label whose initial is taken gets two letters
        (fi) or its first and last (fe)."""
        taken = {v.name for v in self.vars}
        same = [v for v in self.vars if v.label == label]
        if same:
            base = same[0].name.rstrip("0123456789")
            return next(f"{base}{i}" for i in range(2, 999) if f"{base}{i}" not in taken)
        for base in (label[0].lower(), label[:2].lower(), (label[0] + label[-1]).lower()):
            if base not in taken:
                return base
        first = label[0].lower()
        return next(f"{first}{i}" for i in range(2, 999) if f"{first}{i}" not in taken)

    def offers(self, at: str | None = None) -> list[Offer]:
        """The offer set at ``at`` (default the cursor): steps, busiest first, then filters
        not chosen there yet."""
        at = at or self.cursor
        label = self.label_of(at)
        done = {f.prop for f in self.filters if f.var == at}
        steps = [Offer("step", at, step=s) for s in self.terrain.steps_from(label)]
        props = [
            Offer("filter", at, prop=p)
            for p in self.terrain.filters_of(label)
            if p.name not in done
        ]
        return steps + props

    def emphasis(self, offer: Offer) -> float:
        """0 to 1: how much of its kind's traffic an offer carries, on a log scale."""
        same = [o.count for o in self.offers(offer.at) if o.kind == offer.kind]
        top = max(same, default=0)
        return math.log1p(offer.count) / math.log1p(top) if top else 0.0

    def flag(self, name: str, prop: str) -> bool | None:
        """A flag on a variable: None (not asked), True or False."""
        f = next((f for f in self.filters if f.var == name and f.prop == prop), None)
        return None if f is None else f.yes

    # ---- changing ------------------------------------------------------------------------
    def _keep(self) -> None:
        self.history.append(self.snapshot())

    def undo(self) -> bool:
        if not self.history:
            return False
        s = self.history.pop()
        self.vars, self.clauses, self.filters = list(s.vars), list(s.clauses), list(s.filters)
        self.cursor = s.cursor
        return True

    def start_again(self) -> None:
        """Back to the first variable alone (undoable)."""
        self._keep()
        first = self.vars[0]
        self.vars, self.clauses, self.filters = [Var(first.name, first.label)], [], []
        self.cursor = first.name

    def move(self, name: str) -> None:
        """The cursor to another chosen variable (not kept for undo: nothing is chosen)."""
        self.var(name)
        self.cursor = name

    def choose(self, offer: Offer, optional: bool = False) -> str | None:
        """Add the offer's clause or filter; a step's new variable becomes the cursor and its
        name is returned. ``optional``: the clause is an OPTIONAL MATCH ("if any")."""
        self.var(offer.at)
        self._keep()
        if offer.kind == "filter":
            assert offer.prop is not None
            self.filters.append(Filter(offer.at, offer.prop.name, offer.prop.flag))
            return None
        s = offer.step
        assert s is not None
        new = Var(self._fresh(s.target), s.target, offer.at)
        self.vars.append(new)
        a, b = (offer.at, new.name) if s.direction == "out" else (new.name, offer.at)
        self.clauses.append(Clause(a, s.rel, b, new.name, optional))
        self.cursor = new.name
        return new.name

    def set_flag(self, name: str, prop: str, state: bool | None) -> None:
        self._keep()
        self.filters = [f for f in self.filters if not (f.var == name and f.prop == prop)]
        if state is not None:
            self.filters.append(Filter(name, prop, True, state))

    def cycle_flag(self, name: str, prop: str) -> bool | None:
        """Any -> yes -> no -> any; the new state."""
        state = {None: True, True: False, False: None}[self.flag(name, prop)]
        self.set_flag(name, prop, state)
        return state

    def toggle_optional(self, name: str) -> None:
        """The clause that brought ``name`` in made optional, or not."""
        if self.clause_of(name) is None:
            return
        self._keep()
        self.clauses = [
            replace(c, optional=not c.optional) if c.new == name else c for c in self.clauses
        ]

    def would_be(self, offer: Offer) -> tuple[str, str]:
        """The name and noun phrase of the variable a step would bring in, unchanged."""
        twin = self.copy()
        name = twin.choose(offer)
        if name is None:
            return "", offer.text()
        return name, twin.phrase(name)

    # ---- writing -------------------------------------------------------------------------
    def _where(self, name: str) -> list[str]:
        parts = [
            (f"{f.var}.{f.prop}" if f.yes else f"NOT {f.var}.{f.prop}")
            if f.flag
            else f"{f.var}.{f.prop} = ${f.prop}"
            for f in self.filters
            if f.var == name
        ]
        return ["WHERE " + " AND ".join(parts)] if parts else []

    def cypher(self, project: bool = True, limit: bool = True) -> str:
        """The Cypher: a MATCH per clause (OPTIONAL when "if any"), each with its WHERE."""
        first = self.vars[0]
        where = " {project: $project}" if project else ""
        lines = [f"MATCH ({first.name}:{first.label}{where})", *self._where(first.name)]
        for c in self.clauses:
            pa = f"({c.a}:{self.label_of(c.a)})" if c.new == c.a else f"({c.a})"
            pb = f"({c.b}:{self.label_of(c.b)})" if c.new == c.b else f"({c.b})"
            match = "OPTIONAL MATCH" if c.optional else "MATCH"
            lines.append(f"{match} {pa}-[:{c.rel}]->{pb}")
            lines += self._where(c.new)
        tail = " LIMIT $limit" if limit else ""
        lines.append(f"RETURN DISTINCT {', '.join(v.name for v in self.vars)}{tail}")
        return "\n".join(lines)

    def statements(self) -> list[tuple[str, str]]:
        """One statement per clause (subject - predicate - object), with the variable each is
        about; the first says what the first variable is."""
        first = self.vars[0]
        out = [(first.name, f"{first.name} is a {first.label}{self._said(first.name)}.")]
        for c in self.clauses:
            new = self.var(c.new)
            if c.new == c.b:
                s = f"{c.a} {verb(c.rel)} {c.b}, a {new.label}{self._said(c.b)}"
            else:
                s = f"{c.a}, a {new.label}{self._said(c.a)}, {verb(c.rel)} {c.b}"
            out.append((c.new, s + (", if any." if c.optional else ".")))
        return out

    def _said(self, name: str, many: bool = False) -> str:
        be = "are" if many else "is"
        fs = [
            (f"which {be} {f.prop}" if f.yes else f"which {be} not {f.prop}")
            if f.flag
            else f"whose {f.prop} is ${f.prop}"
            for f in self.filters
            if f.var == name
        ]
        return (" " + " and ".join(fs)) if fs else ""

    def phrase(self, name: str, nested: bool = False) -> str:
        """What ``name`` means in this query: "Functions that call f"; ``nested``: every
        reference spelled out ("Functions that call the Functions the Class ... contains")."""
        v = self.var(name)
        c = self.clause_of(name)
        if c is None:
            one = any(not f.flag for f in self.filters if f.var == name)
            return f"{'the' if one else 'every'} {v.label}{self._said(name)}"
        other = c.a if c.new == c.b else c.b
        many = nested and self.var(other).parent is not None  # the one referred to is a set
        ref = (("the " if many else "") + self.phrase(other, True)) if nested else other
        if c.new == c.b:  # (other)-[rel]->(new): "Functions c contains"
            said = IN_A_PHRASE.get(c.rel, verb(c.rel))
            text = f"{plural(v.label)} {ref} {plural_verb(said) if many else said}"
        else:  # (new)-[rel]->(other): "Functions that call f"
            text = f"{plural(v.label)} that {plural_verb(verb(c.rel))} {ref}"
        return text + self._said(name, many=True)

    def title(self, name: str, nested: bool = False) -> str:
        """A card's title: "f2: Functions that call f"."""
        return f"{name}: {self.phrase(name, nested)}"


# ---- recipes: a query rebuilt by choosing offers alone ------------------------------------
# a move: ("filter", prop) | ("step", rel, direction, target) | ("optional", on) |
# ("move", variable); each at the cursor
Move = tuple


def find(q: Query, move: Move) -> Offer | None:
    """The offer at the cursor a move names, if it is offered."""
    for o in q.offers():
        if move[0] == "filter" and o.prop is not None and o.prop.name == move[1]:
            return o
        if move[0] == "step" and o.step is not None:
            if (o.step.rel, o.step.direction, o.step.target) == tuple(move[1:4]):
                return o
    return None


def build(q: Query, moves: Sequence[Move]) -> Query:
    """Make the moves in order; a move not offered raises ``LookupError``. ("optional", on)
    makes the steps after it optional or not."""
    optional = False
    for move in moves:
        if move[0] == "move":
            q.move(move[1])
        elif move[0] == "optional":
            optional = bool(move[1])
        else:
            o = find(q, move)
            if o is None:
                raise LookupError(f"not offered at {q.cursor}: {move}")
            q.choose(o, optional=optional)
    return q
