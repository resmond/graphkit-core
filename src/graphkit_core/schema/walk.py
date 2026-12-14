"""Walks (qt-graphkit D35): a query as a route out from a focus, step by step.

A walk starts at a **focus**: nodes of a label that match some property values, or given nodes.
Each **step** moves along one relationship type in a direction (out, in or both). It may keep
only nodes of one label, and it brings in at most ``cap`` nodes. What step *n* reaches is
ring *n*, and ring 0 is the focus. A node reached twice keeps its lower ring: rings are
measured along the walk.

``parse_walk`` reads a walk from its dict form. Given the source's ``Schema``, it checks every
label and step against what exists, so a walk that cannot match is refused with the reason.
``walk_cypher`` writes the Cypher for a Neo4j source; ``run_walk`` walks an in-memory graph.
``step_options`` lists the steps a walk could take next, from the schema.

Dict form::

    {"focus": {"label": "Function", "where": {"name": "execute"}, "limit": 10},
     "steps": [{"relationship": "CALLS", "direction": "out", "keep": "Function", "cap": 50}],
     "skip": ["<node id>"]}  # optional: nodes never brought in
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.model import Graph
from graphkit_core.schema.model import Schema, StepStats
from graphkit_core.schema.probe import quote

DIRECTIONS = ("out", "in", "both")
CAP = 50  # nodes a step brings in, unless it says
FOCUS_LIMIT = 10  # focus nodes, unless it says
MAX = 1000  # the most either may be


class WalkError(ValueError):
    pass


@dataclass(frozen=True)
class Focus:
    label: str = ""  # "": any label (with ``ids``)
    where: Mapping[str, Any] = field(default_factory=dict)  # property -> value, all equal
    ids: tuple[str, ...] = ()  # model node ids, when the walk starts from given nodes
    limit: int = FOCUS_LIMIT


@dataclass(frozen=True)
class Step:
    relationship: str
    direction: str = "out"
    keep: str = ""  # only nodes of this label; "": any
    cap: int = CAP


@dataclass(frozen=True)
class Walk:
    focus: Focus
    steps: tuple[Step, ...] = ()
    skip: tuple[str, ...] = ()  # node ids never brought in, nor walked through ("exclude this")

    @property
    def relationships(self) -> list[str]:
        return sorted({s.relationship for s in self.steps})

    def to_dict(self) -> dict[str, Any]:
        f: dict[str, Any] = {"limit": self.focus.limit}
        if self.focus.label:
            f["label"] = self.focus.label
        if self.focus.where:
            f["where"] = dict(self.focus.where)
        if self.focus.ids:
            f["ids"] = list(self.focus.ids)
        steps = []
        for s in self.steps:
            d: dict[str, Any] = {"relationship": s.relationship, "direction": s.direction}
            if s.keep:
                d["keep"] = s.keep
            d["cap"] = s.cap
            steps.append(d)
        out: dict[str, Any] = {"focus": f, "steps": steps}
        if self.skip:
            out["skip"] = list(self.skip)
        return out


def _whole(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX:
        raise WalkError(f"{what}: a whole number from 1 to {MAX}")
    return value


def parse_walk(data: Mapping[str, Any], schema: Schema | None = None) -> Walk:
    """A walk from its dict form, checked against ``schema`` when given."""
    if not isinstance(data, Mapping) or not isinstance(data.get("focus"), Mapping):
        raise WalkError("a walk: a focus table, then steps")
    f = data["focus"]
    label = f.get("label", "")
    where = f.get("where") or {}
    ids = f.get("ids") or []
    if not isinstance(label, str) or not isinstance(where, Mapping):
        raise WalkError("focus: a label and a where table")
    if not isinstance(ids, list | tuple) or not all(isinstance(i, str) for i in ids):
        raise WalkError("focus.ids: a list of node ids")
    if not label and not ids:
        raise WalkError("focus: a label, or the nodes to start from")
    if schema is not None and label and schema.label(label) is None:
        raise WalkError(f"focus.label: {label!r} has no nodes; labels: {_names(schema)}")
    focus = Focus(
        label, dict(where), tuple(ids), _whole(f.get("limit", FOCUS_LIMIT), "focus.limit")
    )
    raw = data.get("steps") or []
    if not isinstance(raw, list | tuple):
        raise WalkError("steps: a list")
    steps: list[Step] = []
    for k, s in enumerate(raw):
        if not isinstance(s, Mapping) or not isinstance(s.get("relationship"), str):
            raise WalkError(f"steps[{k}]: a relationship and a direction")
        direction = s.get("direction", "out")
        if direction not in DIRECTIONS:
            raise WalkError(f"steps[{k}].direction: one of {', '.join(DIRECTIONS)}")
        keep = s.get("keep", "") or ""
        step = Step(
            s["relationship"], direction, keep, _whole(s.get("cap", CAP), f"steps[{k}].cap")
        )
        if schema is not None:
            _check_step(schema, Walk(focus, tuple(steps)), step, k)
        steps.append(step)
    skip = data.get("skip") or []
    if not isinstance(skip, list | tuple) or not all(isinstance(i, str) for i in skip):
        raise WalkError("skip: a list of node ids")
    return Walk(focus, tuple(steps), tuple(dict.fromkeys(skip)))


def _names(schema: Schema) -> str:
    return ", ".join(x.label for x in schema.labels)


def _check_step(schema: Schema, before: Walk, step: Step, k: int) -> None:
    sources = ring_labels(before, schema)[-1]
    if not sources:  # the ring before is unknown (a focus by ids only): nothing to check
        return
    options = [o for o in step_options(before, schema) if o.relationship == step.relationship]
    if not options:
        raise WalkError(
            f"steps[{k}].relationship: {step.relationship!r} does not leave "
            f"{', '.join(sorted(sources))}"
        )
    if step.direction != "both" and not any(o.direction == step.direction for o in options):
        there = ", ".join(sorted({o.direction for o in options}))
        raise WalkError(f"steps[{k}].direction: {step.relationship} goes {there} from here")
    if step.keep:
        reached = {t for o in options if step.direction in ("both", o.direction) for t in o.targets}
        if step.keep not in reached:
            raise WalkError(
                f"steps[{k}].keep: {step.relationship} reaches {', '.join(sorted(reached))}"
            )


def ring_labels(walk: Walk, schema: Schema) -> list[set[str]]:
    """The labels each ring can hold: the focus's label, then what each step reaches (its
    ``keep``, or every label the step leads to). An empty set: not known (a focus by ids)."""
    rings: list[set[str]] = [{walk.focus.label} if walk.focus.label else set()]
    for s in walk.steps:
        if s.keep:
            rings.append({s.keep})
            continue
        reached: set[str] = set()
        for label in rings[-1]:
            for d in ("out", "in"):
                if s.direction in ("both", d):
                    st = schema.step(label, s.relationship, d)
                    if st is not None:
                        reached |= set(st.targets)
        rings.append(reached)
    return rings


def step_options(walk: Walk, schema: Schema) -> list[StepStats]:
    """The steps the walk could take next, from its last ring's labels, busiest first."""
    out: dict[tuple[str, str, str], StepStats] = {}
    for label in ring_labels(walk, schema)[-1]:
        for st in schema.steps_from(label):
            out[st.key] = st
    return sorted(out.values(), key=lambda s: (-s.fan_out.edges, s.relationship, s.direction))


# ---- Neo4j -----------------------------------------------------------------------------
def walk_cypher(
    walk: Walk, project: str = "", exclude: Iterable[str] = (), limit: int = 300
) -> tuple[str, dict[str, Any]]:
    """Cypher for ``walk``: one row per node reached, as ``n`` with its ``ring``, ordered by
    ring; then ``reached`` (how many each step reached before its cap) on every row.
    ``$ids`` are Neo4j elementIds when the focus names nodes. At most ``limit`` + 1 rows (one
    more than the limit says the result was cut)."""
    params: dict[str, Any] = {"limit": limit + 1, "focus_limit": walk.focus.limit}
    if project:
        params["project"] = project
    skip = sorted(set(exclude))
    if skip:
        params["exclude"] = skip
    if walk.skip:
        params["skip"] = list(walk.skip)

    def ok(var: str) -> list[str]:
        out = []
        if project:
            out.append(f"{var}.project = $project")
        if skip:
            out.append(f"NOT any(l IN labels({var}) WHERE l IN $exclude)")
        if walk.skip:
            out.append(f"NOT elementId({var}) IN $skip")
        return out

    f = walk.focus
    label = f":{quote(f.label)}" if f.label else ""
    conds = ok("n0")
    for i, (k, v) in enumerate(sorted(f.where.items())):
        params[f"k{i}"], params[f"v{i}"] = k, v
        conds.append(f"n0[$k{i}] = $v{i}")
    if f.ids:
        params["ids"] = list(f.ids)
        conds.append("elementId(n0) IN $ids")
    where = f" WHERE {' AND '.join(conds)}" if conds else ""
    lines = [f"MATCH (n0{label}){where}", "WITH n0 LIMIT $focus_limit", "WITH collect(n0) AS r0"]
    kept = ["r0"]
    for i, s in enumerate(walk.steps, start=1):
        a, b = {"out": ("-", "->"), "in": ("<-", "-"), "both": ("-", "-")}[s.direction]
        keep = f":{quote(s.keep)}" if s.keep else ""
        cond = ok("b")
        params[f"cap{i}"] = s.cap
        lines += [
            f"UNWIND (CASE WHEN r{i - 1} = [] THEN [null] ELSE r{i - 1} END) AS a",
            f"OPTIONAL MATCH (a){a}[:{quote(s.relationship)}]{b}(b{keep})"
            + (f" WHERE {' AND '.join(cond)}" if cond else ""),
            f"WITH {', '.join(kept)}, collect(DISTINCT b) AS c{i}",
            f"WITH {', '.join(kept)}, c{i}[0..$cap{i}] AS r{i}, size(c{i}) AS t{i}",
        ]
        kept += [f"r{i}", f"t{i}"]
    rings = [f"r{i}" for i in range(len(walk.steps) + 1)]
    totals = [f"t{i}" for i in range(1, len(walk.steps) + 1)]
    pairs = " + ".join(f"[x IN {r} | [x, {i}]]" for i, r in enumerate(rings))
    reached = f"[{', '.join(totals)}]" if totals else "[]"
    lines += [
        f"WITH {reached} AS reached, {pairs} AS pairs",
        "UNWIND pairs AS pair",
        "WITH pair[0] AS n, min(pair[1]) AS ring, reached",
        "WITH n, ring, reached ORDER BY ring LIMIT $limit",
        # plain data, as sources.neo4j.FACTS: the driver makes no node objects
        "RETURN {id: elementId(n), labels: labels(n), properties: properties(n)} AS n,"
        " ring, reached ORDER BY ring",
    ]
    return "\n".join(lines), params


# ---- an in-memory graph ----------------------------------------------------------------
def run_walk(graph: Graph, walk: Walk, limit: int = 300) -> tuple[dict[str, int], list[int], bool]:
    """Walk ``graph`` (node types stand for labels): each node reached with its ring, how
    many each step reached before its cap, and whether ``limit`` cut the result."""
    f = walk.focus
    skip = set(walk.skip)
    if f.ids:
        start = [i for i in f.ids if i in graph and i not in skip]
    else:
        start = [
            n.id
            for n in graph.nodes.values()
            if (not f.label or n.type == f.label)
            and n.id not in skip
            and all(n.properties.get(k) == v for k, v in f.where.items())
        ]
    ring: dict[str, int] = {i: 0 for i in start[: f.limit]}
    current: Sequence[str] = list(ring)
    reached: list[int] = []
    for k, s in enumerate(walk.steps, start=1):
        found: dict[str, None] = {}
        for a in current:
            for b in graph.neighbors(a, s.direction, [s.relationship]):
                if b not in skip and (not s.keep or graph.node(b).type == s.keep):
                    found[b] = None
        reached.append(len(found))
        current = list(found)[: s.cap]
        for b in current:
            ring.setdefault(b, k)
    ordered = sorted(ring.items(), key=lambda kv: kv[1])
    cut = len(ordered) > limit
    return dict(ordered[:limit]), reached, cut


def walk_note(walk: Walk, reached: Sequence[int], cut: bool, limit: int) -> str:
    """What the caps and the limit held back, e.g. "step 1: 50 of 1,204"."""
    out = [
        f"step {k}: {s.cap} of {n:,}"
        for k, (s, n) in enumerate(zip(walk.steps, reached, strict=False), start=1)
        if n > s.cap
    ]
    if cut:
        out.append(f"limit {limit} reached")
    return "; ".join(out)
