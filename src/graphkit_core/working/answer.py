"""The answer to "if I change this, what else is affected, which tests would notice, and who knows
this code?", read from a working graph, in four parts: affected, would notice, who knows, not
seen. Plain data with a short text form; every item names the nodes and edges it stands for, and
``why`` explains any of them: the step that found it, or the rule and the edges beneath it.

The answer is read by **part** (each step says which part of the answer it feeds, codegraph's
form) and by kind of edge, never by a question's step names, so any question with these parts
can be answered (requirement 13). ``Reading`` names the kinds of edge. Nothing here names a
project's types.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import PurePath
from typing import Any

from graphkit_core.model import Edge
from graphkit_core.working.compile import WorkingGraph
from graphkit_core.working.derive import ABOUT, WOULD_NOTICE, Edges, reach, short_name, would_notice


@dataclass(frozen=True)
class Reading:
    """The kinds of edge the answer reads, as the source names them. Parts: ``subject`` (the
    thing asked about -RUNS-> the function it runs), ``shared`` (who else calls what it calls;
    which other things run those), ``reach`` (what is called in turn, and written), ``tests``
    and ``history``. The threshold for following a function is the person's input that the
    ``shared`` part takes (default ``FEW``)."""

    edges: Edges = Edges()
    writes_type: str = "WRITES"
    function: str = "Function"  # the label of what is called
    inherited: str = "inherited"  # on the subject's link: the function is a base class's


FEW = 5


def _given(wg: WorkingGraph, part: str) -> list[Any]:
    """The person's inputs that the steps of a part take, in order."""
    out = []
    for step in wg.question.in_part(part):
        for sources in step.inputs.values():
            if sources[0].startswith("inputs."):
                out.append(wg.inputs.get(sources[0].removeprefix("inputs.")))
    return out


@dataclass(frozen=True)
class Item:
    text: str
    ids: tuple[str, ...] = ()  # the working graph's nodes and edges (or steps) it stands for
    facts: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Half:
    """What a change in one function reaches: the types that run it, the tests that notice."""

    function: str
    name: str
    types: tuple[str, ...]
    tests: int
    about: int  # of them, tests about one of the types


@dataclass(frozen=True)
class Answer:
    question: str
    inputs: Mapping[str, Any]
    revision: str
    affected: tuple[Item, ...]
    halves: tuple[Half, ...]
    would_notice: tuple[Item, ...]
    who_knows: tuple[Item, ...]
    not_seen: tuple[Item, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def text(self, files: int = 5) -> str:
        """A short text form."""
        subject = ", ".join(f"{k} {v}" for k, v in self.inputs.items())
        out = [f"{self.question} ({subject}; read at {self.revision or 'an unknown revision'})"]
        if self.halves:
            out += ["", "A change in ... reaches"]
            for h in self.halves:
                out.append(
                    f"  {h.name}: {', '.join(h.types) or 'no type'}; "
                    f"{h.tests} tests ({h.about} about it)"
                )
        out += ["", "Affected"] + [f"  {i.text}" for i in self.affected]
        out += ["", "Would notice"]
        first = self.halves[0].function if self.halves else None
        mine = [i for i in self.would_notice if i.facts.get("function") == first]
        about = [i for i in mine if i.facts.get("strength") == ABOUT]
        rest = [i for i in mine if i not in about]
        out += [f"  {i.text}" for i in about]
        out += [f"  {i.text}" for i in rest[:files]]
        if len(rest) > files:
            n = sum(len(i.ids) for i in rest[files:])
            out.append(f"  ... {n} more tests in {len(rest) - files} more files")
        out += [f"  {i.text}" for i in self.would_notice if i not in mine]
        out += ["", "Who knows"] + [f"  {i.text}" for i in self.who_knows]
        out += ["", "Not seen"] + [f"  {i.text}" for i in self.not_seen]
        return "\n".join(out)


def test_name(name: str) -> str:
    """A test's name as a person reads it beside its file: a dotted Python name keeps its
    last two parts (``a.b.TestPad.TestPad.testBoxCase`` -> ``TestPad.testBoxCase``); a C++
    name (with ``::``) stays whole."""
    if "::" in name or name.count(".") < 2:
        return name
    return ".".join(name.rsplit(".", 2)[-2:])


def _tests(n: int) -> str:
    return "1 test that creates" if n == 1 else f"{n} tests that create"


def _name(wg: WorkingGraph, node_id: str) -> str:
    return wg.graph.node(node_id).label if node_id in wg.graph else node_id


def answer(wg: WorkingGraph, reading: Reading = Reading()) -> Answer:
    """Derive *would notice* (afresh) and read the four parts from the working graph."""
    g, r = wg.graph, reading
    few = next((int(v) for v in _given(wg, "shared") if isinstance(v, int)), FEW)
    subject = next((str(v) for v in _given(wg, "subject")), "")
    g.discard_derived(WOULD_NOTICE)
    noticed = would_notice(g, few, r.edges)

    starts = wg.edges_in("subject", r.edges.runs)
    start_fns = list(dict.fromkeys(e.target for e in starts))
    shared_calls = wg.edges_in("shared", r.edges.calls)
    shared_fns = list(dict.fromkeys(e.target for e in shared_calls if e.target not in start_fns))
    runs = [e for e in g.edges.values() if e.type == r.edges.runs]

    # ---- the halves: one per function a change could be made in ------------------------
    by_function: dict[str, list[Edge]] = {}
    for e in noticed:
        by_function.setdefault(e.target, []).append(e)
    halves = []
    for f in start_fns + shared_fns:
        types = sorted({e.source for e in runs if f in reach(g, e.target, few, r.edges)})
        tests = by_function.get(f, [])
        about = sum(1 for e in tests if e.properties["strength"] == ABOUT)
        halves.append(Half(f, _name(wg, f), tuple(types), len({e.source for e in tests}), about))

    # ---- affected ------------------------------------------------------------------------
    affected: list[Item] = []
    for e in runs:
        if e.source != subject:
            affected.append(
                Item(
                    f"{e.source}: its recompute runs {_name(wg, e.target)}",
                    (e.source, e.id),
                    {"kind": "type"},
                )
            )
    for f in shared_fns:
        others = [e for e in shared_calls if e.target == f and e.source not in (*start_fns, f)]
        callers = ", ".join(_name(wg, e.source) for e in others)
        affected.append(
            Item(
                f"{_name(wg, f)}, also called by {callers}"
                if others
                else f"{_name(wg, f)}: called from here only",
                (f, *(e.id for e in others)),
                {"kind": "shared"},
            )
        )
    inside = [n for n in wg.nodes_in("reach", r.function) if n.id not in (*start_fns, *shared_fns)]
    own = [n for n in inside if n.properties.get(r.edges.callers) == 1]
    for n in own:
        affected.append(Item(f"{n.label}: called from here only", (n.id,), {"kind": "own"}))
    counted = [n for n in inside if n not in own]
    if counted:
        top = max(counted, key=lambda n: n.properties.get(r.edges.callers) or 0)
        affected.append(
            Item(
                f"{len(counted)} more functions called, each with other callers too (up to "
                f"{top.label}, {top.properties.get(r.edges.callers, 0):,} callers): counted, "
                "not followed",
                (*(s.id for s in wg.question.in_part("reach")), *(n.id for n in counted)),
                {"kind": "counted", "count": len(counted)},
            )
        )
    for e in wg.edges_in("reach", r.writes_type):
        if not any(e.target in i.ids for i in affected if i.facts.get("kind") == "writes"):
            affected.append(
                Item(f"writes {_name(wg, e.target)}", (e.target, e.id), {"kind": "writes"})
            )

    # ---- would notice: the first function's tests, then what each later one adds ----------
    notice: list[Item] = []
    seen: set[str] = set()
    for h in halves:
        tests = [e for e in by_function.get(h.function, []) if e.source not in seen]
        seen |= {e.source for e in tests}
        extra = "" if h is halves[0] else f" (only through {h.name})"
        for e in tests:
            if e.properties["strength"] == ABOUT:
                n = g.node(e.source)
                via = short_name(str(e.properties["via"]))
                file = PurePath(str(n.properties.get("file", ""))).name
                notice.append(
                    Item(
                        f"{test_name(n.label)} ({file}): about {via}{extra}",
                        (e.id,),
                        {"strength": ABOUT, "function": h.function},
                    )
                )
        files: dict[str, list[Edge]] = {}
        for e in tests:
            if e.properties["strength"] != ABOUT:
                files.setdefault(str(g.node(e.source).properties.get("file", "")), []).append(e)
        for file, es in sorted(files.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            vias = Counter(short_name(str(e.properties["via"])) for e in es)
            notice.append(
                Item(
                    f"{file}: {_tests(len(es))} {' or '.join(sorted(vias))}{extra}",
                    tuple(e.id for e in es),
                    {"strength": es[0].properties["strength"], "function": h.function},
                )
            )

    # ---- who knows ---------------------------------------------------------------------
    knows = []
    for n in wg.nodes_in("history"):
        p = n.properties
        top = ", ".join(p.get("top_authors") or ())
        knows.append(
            Item(
                f"{n.id}: {p.get('commits', '?')} commits, {p.get('authors', '?')} authors"
                + (f", most by {top}" if top else "")
                + (f"; last {p['last']}" if p.get("last") else ""),
                (n.id,),
                dict(p),
            )
        )

    # ---- not seen ----------------------------------------------------------------------
    unseen: list[Item] = []
    if not starts:
        unseen.append(
            Item(
                f"Could not follow {subject}: nothing was found for it to run; nothing below "
                "it was asked.",
                tuple(s.id for s in wg.question.in_part("subject")),
            )
        )
    for e in starts:
        if e.properties.get(r.inherited):
            sharing = [t for t in runs if t.target == e.target and t.source != e.source]
            unseen.append(
                Item(
                    f"{e.source} has no {short_name(_name(wg, e.target))}() of its own: it "
                    f"inherits {_name(wg, e.target)}, so a change there reaches every type "
                    f"that inherits it too ({', '.join(t.source for t in sharing)}).",
                    (e.id, *(t.id for t in sharing)),
                )
            )
    limits: dict[str, list[str]] = {}
    for step in wg.question.steps:
        if starts and not wg.rows.get(step.id):
            unseen.append(Item(f"Step {step.id} found nothing: {step.ask}", (step.id,)))
        for limit in step.limits:
            limits.setdefault(limit, []).append(step.id)
    for limit, sids in limits.items():
        where = f"step{'s' if len(sids) > 1 else ''} {', '.join(sids)}"
        unseen.append(Item(f"{limit} ({where})", tuple(sids), {"steps": sids}))

    return Answer(
        wg.question.ask,
        dict(wg.inputs),
        wg.revision,
        tuple(affected),
        tuple(halves),
        tuple(notice),
        tuple(knows),
        tuple(unseen),
    )


# ---- why is this here? -------------------------------------------------------------------
def why(wg: WorkingGraph, item_id: str) -> dict[str, Any]:
    """Why a node, an edge or a step is in the answer: the steps that found it, or the rule
    that derived it and, beneath, why each edge it rests on is there."""
    steps = {s.id: s for s in wg.question.steps}
    if item_id in steps:
        return {"id": item_id, "step": item_id, "ask": steps[item_id].ask}
    found = [{"step": s, "ask": steps[s].ask} for s in wg.found_by.get(item_id, ())]
    edge = wg.graph.edges.get(item_id)
    if edge is None:
        if item_id not in wg.graph:
            raise KeyError(item_id)
        node = wg.graph.node(item_id)
        if node.computed and not found:
            members = [e for e in wg.graph.edges_of(item_id, "in") if e.derived]
            return {
                "id": item_id,
                "node": node.label,
                "derived": node.properties.get("rule", ""),
                "members": len(members),
            }
        return {"id": item_id, "node": _name(wg, item_id), "found_by": found}
    out: dict[str, Any] = {
        "id": item_id,
        "edge": f"{_name(wg, edge.source)} -{edge.type}-> {_name(wg, edge.target)}",
    }
    if edge.derived:
        out["rule"] = edge.rule
        out["properties"] = dict(edge.properties)
        out["rests_on"] = [why(wg, i) for i in edge.rests_on]
    else:
        out["found_by"] = found
    return out


def why_text(wg: WorkingGraph, item_id: str) -> str:
    def lines(w: Mapping[str, Any], depth: int) -> list[str]:
        pad = "  " * depth
        head = w.get("edge") or w.get("node") or f"step {w['step']}: {w['ask']}"
        if "derived" in w:
            return [f"{pad}{head}  [derived by rule {w['derived']}: {w['members']} members]"]
        if "rule" in w:
            props = ", ".join(f"{k} {v}" for k, v in w["properties"].items())
            out = [f"{pad}{head}  [rule {w['rule']}: {props}], resting on"]
            for sub in w["rests_on"]:
                out += lines(sub, depth + 1)
            return out
        by = "; ".join(f"step {f['step']} ({f['ask']})" for f in w.get("found_by", ()))
        return [f"{pad}{head}" + (f"  [found by {by}]" if by else "")]

    return "\n".join(lines(why(wg, item_id), 0))
