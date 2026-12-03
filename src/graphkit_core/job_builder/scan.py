"""The scan model's rules (proposal B4, qt-graphkit-vscode ``scan-model.yaml``): a job draft as a
hierarchy of nodes, each with a state (empty, filled, problem), a one-line summary and the
problems that hold it back. No UI: the Job Builder panel (``projection.builder``) draws what
this says, and Claude reads the same through ``read_job_draft``.

Node ids, in tree order::

    job
      intent
      selection
      traversal
        pass:<n>      (1-based, in run order)
      context
      task
      runs
        dry-run
        pilot

Every change, by anyone, recomputes every node (``evaluate``) before the panel is described.

**Facts.** Some rules need facts about the job's source: its named queries and relationship
types. The host gathers them from the source config without connecting (``Facts``); with none,
those rules say what they could not check instead of guessing. Counts and fan-out need a
connection and come later; until then a pass's depth is checked against its limit only.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.job_builder.draft import RUNNER_WAITS, JobDraft, Pass
from graphkit_core.job_builder.parts import PartsCatalog, PartsError

EMPTY, FILLED, PROBLEM = "empty", "filled", "problem"
SAVE_BLOCKERS = ("job", "intent", "selection", "task")  # a problem here stops the save
PILOT_SIZE = (3, 5)


@dataclass(frozen=True)
class Facts:
    """What the rules know of the job's source (gathered by the host, never by connecting)."""

    source: str = ""  # the source config's name; "" when the job has none
    known: bool = False  # the source's description was read
    queries: tuple[Any, ...] = ()  # QuerySpec: name, title, params, doc
    edge_types: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()  # every configured source, for the job's choice
    problem: str = ""  # why the facts are missing (a config error), if they are

    def query(self, name: str) -> Any | None:
        return next((q for q in self.queries if q.name == name), None)


@dataclass
class NodeState:
    state: str  # EMPTY, FILLED or PROBLEM
    summary: str
    problems: list[str] = field(default_factory=list)  # something is wrong
    notes: list[str] = field(default_factory=list)  # what could not be checked, and why
    missing: list[str] = field(default_factory=list)  # required, not given yet (state empty)


def _state(problems: list[str], filled: bool) -> str:
    return PROBLEM if problems else FILLED if filled else EMPTY


def _spec(catalog: PartsCatalog, kind: str, ref: str) -> Any:
    try:
        return catalog.resolve(kind, ref).spec
    except PartsError:
        return None


def _parts(draft: JobDraft, catalog: PartsCatalog, pairs: Sequence[tuple[str, str]]) -> list[str]:
    out = []
    for kind, attr in pairs:
        ref = getattr(draft, attr)
        if ref:
            try:
                catalog.resolve(kind, ref)
            except PartsError as exc:
                out.append(str(exc))
    return out


def selection(draft: JobDraft, facts: Facts, catalog: PartsCatalog) -> NodeState:
    problems = _parts(draft, catalog, (("query", "query"), ("parameter-set", "parameter_set")))
    notes: list[str] = []
    if draft.source_query and draft.query:
        problems.append("a named query or a query part, not both")
    if draft.source_query:
        spec = facts.query(draft.source_query) if facts.known else None
        if facts.known and spec is None:
            problems.append(f"{facts.source} has no named query {draft.source_query!r}")
        elif spec is not None:
            pset = _spec(catalog, "parameter-set", draft.parameter_set) or {}
            given = dict(pset.get("params", pset)) if isinstance(pset, Mapping) else {}
            given.update(draft.source_params)
            missing = [p for p in spec.params if not str(given.get(p, "")).strip()]
            if missing:
                problems.append(f"{draft.source_query} needs {', '.join(missing)}")
        else:
            notes.append(
                "the query's parameters are not checked: "
                + (facts.problem or "the job names no source")
            )
    what = (
        f"named query {draft.source_query}"
        if draft.source_query
        else f"query {draft.query}"
        if draft.query
        else "no targets chosen"
    )
    if draft.sample:
        what += f", sample of {len(draft.sample)}"
    filled = bool(draft.source_query or draft.query)
    missing = [] if filled else ["no targets chosen"]
    return NodeState(_state(problems, filled), what, problems, notes, missing)


def one_pass(p: Pass, facts: Facts) -> NodeState:
    problems: list[str] = []
    missing = [] if p.edge else ["a pass has no relationship type"]
    if p.edge and facts.known and facts.edge_types and p.edge not in facts.edge_types:
        problems.append(f"{facts.source} has no relationship type {p.edge!r}")
    stops = f", stops at {len(p.stop_at)}" if p.stop_at else ""
    return NodeState(
        _state(problems, bool(p.edge)),
        f"{p.direction}, {p.edge or '?'}, depth {p.depth}{stops}",
        problems,
        ["the fan-out estimate needs counts from the source (later)"],
        missing,
    )


def traversal(draft: JobDraft, catalog: PartsCatalog) -> NodeState:
    problems = _parts(draft, catalog, (("traversal-plan", "traversal_plan"),))
    if draft.traversal_plan and draft.passes:
        problems.append("a traversal plan or passes, not both")
    if draft.passes:
        what = f"{len(draft.passes)} pass(es)"
    else:
        what = draft.traversal_plan or "none: each target on its own"
    return NodeState(_state(problems, bool(draft.passes or draft.traversal_plan)), what, problems)


def context(draft: JobDraft, catalog: PartsCatalog) -> NodeState:
    problems = _parts(draft, catalog, (("context-policy", "context_policy"),))
    parts = [draft.context_policy] if draft.context_policy else []
    if draft.budget_tokens:
        parts.append(f"budget {draft.budget_tokens} tokens")
    return NodeState(
        _state(problems, bool(parts)),
        ", ".join(parts) or "none: the job's context templates only",
        problems,
        ["whether the pack fits the budget is estimated by codegraph's runner (later)"]
        if draft.budget_tokens
        else [],
    )


def task(draft: JobDraft, catalog: PartsCatalog) -> NodeState:
    problems = _parts(draft, catalog, (("prompt", "prompt"), ("output-schema", "output_schema")))
    absent_parts = [
        k.replace("_", " ") for k in ("prompt", "output_schema") if not getattr(draft, k)
    ]
    missing = ["no " + " and no ".join(absent_parts)] if absent_parts else []
    if not problems and not missing:
        schema = _spec(catalog, "output-schema", draft.output_schema)
        prompt = json.dumps(_spec(catalog, "prompt", draft.prompt) or "")
        required = schema.get("required") if isinstance(schema, Mapping) else None
        absent = [str(f) for f in required or () if str(f) not in prompt]
        if absent:
            problems.append(f"the prompt does not name {', '.join(absent)} (the schema needs it)")
    what = ", ".join(x for x in (draft.prompt, draft.output_schema) if x) or "no prompt yet"
    model = f"thinking {'on' if draft.thinking else 'off'}, max {draft.max_tokens}"
    return NodeState(_state(problems, not missing), f"{what}; {model}", problems, [], missing)


def pilot(draft: JobDraft) -> NodeState:
    problems = []
    n = len(draft.pilot_targets)
    if n and not PILOT_SIZE[0] <= n <= PILOT_SIZE[1]:
        problems.append(f"a pilot runs on {PILOT_SIZE[0]} to {PILOT_SIZE[1]} targets, not {n}")
    what = f"{n} target(s)" if n else "targets: the first of the selection"
    return NodeState(_state(problems, bool(n)), what, problems, [RUNNER_WAITS])


def evaluate(draft: JobDraft, facts: Facts, catalog: PartsCatalog) -> dict[str, NodeState]:
    """Every node's state, in tree order."""
    out: dict[str, NodeState] = {}
    intent_ok = bool(draft.work_item)
    out["intent"] = NodeState(
        FILLED if intent_ok else EMPTY,
        f"{draft.work_item} {draft.work_item_version}".strip() if intent_ok else "no work item",
        missing=[] if intent_ok else ["no work item"],
    )
    out["selection"] = selection(draft, facts, catalog)
    out["traversal"] = traversal(draft, catalog)
    for i, p in enumerate(draft.passes, 1):
        out[f"pass:{i}"] = one_pass(p, facts)
    out["context"] = context(draft, catalog)
    out["task"] = task(draft, catalog)
    out["runs"] = NodeState(EMPTY, "waits for codegraph's job runner", [], [RUNNER_WAITS])
    out["dry-run"] = NodeState(EMPTY, "not there yet", [], [RUNNER_WAITS])
    out["pilot"] = pilot(draft)
    job_problems = []
    if draft.source and facts.sources and draft.source not in facts.sources:
        job_problems.append(f"no source {draft.source!r} in the source config")
    job_missing = [] if draft.name else ["no job name"]
    out = {"job": NodeState(EMPTY, "", job_problems, [], job_missing)} | out
    blockers = save_problems(out)
    out["job"] = NodeState(
        _state(job_problems, not job_missing),
        "ready to save" if not blockers else f"{len(blockers)} thing(s) to do before saving",
        job_problems,
        [],
        job_missing,
    )
    return out


def save_problems(states: Mapping[str, NodeState]) -> list[str]:
    """What stops the job from being saved: problems in the job, intent, selection or task, and
    in any pass (a pass that cannot run would be saved as such)."""
    keys = [*SAVE_BLOCKERS, *(k for k in states if k.startswith("pass:"))]
    return [p for k in keys for p in (*states[k].missing, *states[k].problems)]
