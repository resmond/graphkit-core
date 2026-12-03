"""A job definition while the job builder works on it (no Qt), and saving it.

The builder's eight steps fill a ``JobDraft``; saving writes it as a ``job`` part beside its work
item (``.work-items/<id>/jobs/job/<name>/``) and a new iteration of the work item that links it.

The ``spec`` it writes is provisional until codegraph publishes the job definition's JSON Schema
(its brief item 3): it names the parts by pinned reference (``name@v2-a91b``, brief items 5
and 14), so a saved job always means the same parts::

    work_item: {id: 2026-12-02-pad-callers-7f3a, version: v2-a91b}
    selection:
      source_query: {name: callers, params: {symbol: Pad}}   # the view's named query, or
      query: callers-of-class@v2-a91b                         # a query part (Cypher)
      parameter_set: freecad-pad@v1-0c4e
    traversal_plan: up-then-down@v1-77d0
    context_policy: two-classes-back@v1-1d2e
    prompt: explain-override@v3-7c1e
    output_schema: finding@v1-55aa
    model: {thinking: false, max_tokens: 4096}

Proposal B4 adds the scan model's fields (``scan.py`` holds its rules), each written only when
set: the ``source`` whose named queries and relationship types the job uses, a ``sample`` of
targets to try (under ``selection``), ``traversal_passes`` (provisional, codegraph owns the final
schema), ``context_budget_tokens`` and ``pilot_targets``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Any

import yaml

from graphkit_core.job_builder.parts import PartsCatalog, PartsError, PartVersion, parse_ref
from graphkit_core.work_items.store import ITERATION_TEMPLATE, Version, WorkItemStore

STEPS = (
    ("intent", "Intent"),
    ("selection", "Selection"),
    ("traversal", "Traversal plan"),
    ("context", "Context policy"),
    ("task", "Task"),
    ("dry-run", "Dry run"),
    ("pilot", "Pilot run"),
    ("save", "Save and execute"),
)
RUNNER_WAITS = "needs codegraph's job runner (its brief items 1, 2 and 13), not there yet"

# Which part kinds each step uses, and the field of the draft each one fills.
STEP_PARTS: dict[str, tuple[tuple[str, str], ...]] = {
    "selection": (("query", "query"), ("parameter-set", "parameter_set")),
    "traversal": (("traversal-plan", "traversal_plan"),),
    "context": (("context-policy", "context_policy"),),
    "task": (("prompt", "prompt"), ("output-schema", "output_schema")),
}

QUESTIONS = {
    "intent": "Read the work item and tell me, in a few lines, what the job has to find out and "
    "what its results should look like.",
    "selection": "Which nodes should the job run on? Suggest a named query of the source and its "
    "parameters, or a query part from the catalog.",
    "traversal": "Does the job need to walk the graph from each target (which edge, which "
    "direction, in what order and passes)? Suggest a traversal plan part or say none is needed.",
    "context": "What should each step see? Suggest a context policy: pinned parts, what to "
    "include at each distance along the walk, and a token budget.",
    "task": "Suggest the prompt and output schema parts, and whether thinking is worth its cost "
    "for this job.",
    "dry-run": "What should the dry run tell us about this job before it runs?",
    "pilot": "Which 3 to 5 targets would make a good pilot run, and why?",
    "save": "Review the whole job definition before I save it: is anything missing or risky?",
}


DIRECTIONS = ("up", "down", "both")
MAX_DEPTH = 5


@dataclass(frozen=True)
class Pass:
    """One traversal pass: from the nodes reached so far, along ``edge`` (provisional)."""

    direction: str = "up"
    edge: str = ""
    depth: int = 1
    stop_at: tuple[str, ...] = ()

    def to_spec(self) -> dict[str, Any]:
        out: dict[str, Any] = {"direction": self.direction, "edge": self.edge, "depth": self.depth}
        if self.stop_at:
            out["stop_at"] = list(self.stop_at)
        return out

    @classmethod
    def from_value(cls, value: Any) -> Pass:
        """A pass from a mapping (a tool call, a saved spec), checked."""
        if isinstance(value, Pass):
            value = value.to_spec()
        if not isinstance(value, Mapping):
            raise ValueError("a pass is a mapping: direction, edge, depth, stop_at")
        wrong = sorted(set(value) - {"direction", "edge", "depth", "stop_at"})
        if wrong:
            raise ValueError(
                f"a pass takes direction, edge, depth, stop_at; not {', '.join(wrong)}"
            )
        direction = str(value.get("direction", "up"))
        if direction not in DIRECTIONS:
            raise ValueError(f"a pass's direction is one of {', '.join(DIRECTIONS)}")
        depth = value.get("depth", 1)
        if isinstance(depth, bool) or not isinstance(depth, int) or not 1 <= depth <= MAX_DEPTH:
            raise ValueError(f"a pass's depth is a whole number from 1 to {MAX_DEPTH}")
        return cls(direction, str(value.get("edge", "")).strip(), depth, ids(value.get("stop_at")))


def ids(value: Any) -> tuple[str, ...]:
    """Node ids from a list or a comma-separated string, without blanks or repeats."""
    items = value.split(",") if isinstance(value, str) else list(value or ())
    out: list[str] = []
    for x in items:
        x = str(x).strip()
        if x and x not in out:
            out.append(x)
    return tuple(out)


@dataclass
class JobDraft:
    work_item: str = ""
    work_item_version: str = ""  # v<n>-<hex>
    name: str = ""
    source_query: str = ""  # a named query of the view's source, previewed in the view
    source_params: dict[str, str] = field(default_factory=dict)
    query: str = ""  # or a query part (pinned reference)
    parameter_set: str = ""
    traversal_plan: str = ""
    context_policy: str = ""
    prompt: str = ""
    output_schema: str = ""
    thinking: bool = False
    max_tokens: int = 4096
    notes: str = ""  # the job's notes when saved (not part of its spec)
    # B4: the scan model's fields
    source: str = ""  # the source config's name; its named queries and relationship types
    sample: tuple[str, ...] = ()  # targets to try the selection on
    passes: tuple[Pass, ...] = ()  # traversal passes, in order (provisional)
    budget_tokens: int = 0  # the context budget for one target; 0: none set
    pilot_targets: tuple[str, ...] = ()

    def step_state(self, step: str) -> tuple[bool, str]:
        """(ready, what is there or missing) for one step."""
        if step == "intent":
            ok = bool(self.work_item)
            return (
                ok,
                f"work item {self.work_item} {self.work_item_version}" if ok else "no work item",
            )
        if step == "selection":
            if self.source_query and self.query:
                return False, "a named query or a query part, not both"
            if self.source_query:
                return True, f"source query {self.source_query}"
            if self.query:
                return True, f"query {self.query}"
            return False, "no targets chosen"
        if step == "traversal":
            if self.traversal_plan and self.passes:
                return False, "a traversal plan or passes, not both"
            if self.passes:
                return True, f"{len(self.passes)} pass(es)"
            return True, self.traversal_plan or "none: each target on its own"
        if step == "context":
            return True, self.context_policy or "none: the job's context templates only"
        if step == "task":
            missing = [k for k in ("prompt", "output_schema") if not getattr(self, k)]
            if missing:
                return False, "no " + " and no ".join(m.replace("_", " ") for m in missing)
            return True, f"{self.prompt}, {self.output_schema}"
        if step in ("dry-run", "pilot"):
            return False, RUNNER_WAITS
        if step == "save":
            problems = self.problems()
            return not problems, "; ".join(problems) or f"ready to save as {self.name}"
        raise KeyError(step)

    def problems(self) -> list[str]:
        """What stops the draft from being saved."""
        out = []
        if not self.name:
            out.append("no job name")
        for step in ("intent", "selection", "task"):
            ok, why = self.step_state(step)
            if not ok:
                out.append(why)
        return out

    def to_spec(self) -> dict[str, Any]:
        selection: dict[str, Any] = {}
        if self.source_query:
            selection["source_query"] = {
                "name": self.source_query,
                "params": dict(self.source_params),
            }
        if self.query:
            selection["query"] = self.query
        if self.parameter_set:
            selection["parameter_set"] = self.parameter_set
        if self.sample:
            selection["sample"] = list(self.sample)
        spec: dict[str, Any] = {
            "work_item": {"id": self.work_item, "version": self.work_item_version},
        }
        if self.source:
            spec["source"] = self.source
        spec["selection"] = selection
        for key in ("traversal_plan", "context_policy", "prompt", "output_schema"):
            if getattr(self, key):
                spec[key] = getattr(self, key)
        if self.passes:
            spec["traversal_passes"] = [p.to_spec() for p in self.passes]
        if self.budget_tokens:
            spec["context_budget_tokens"] = self.budget_tokens
        spec["model"] = {"thinking": self.thinking, "max_tokens": self.max_tokens}
        if self.pilot_targets:
            spec["pilot_targets"] = list(self.pilot_targets)
        return spec

    @classmethod
    def from_spec(cls, name: str, spec: Mapping[str, Any]) -> JobDraft:
        wi = spec.get("work_item") or {}
        sel = spec.get("selection") or {}
        sq = sel.get("source_query") or {}
        model = spec.get("model") or {}
        return cls(
            work_item=str(wi.get("id", "")),
            work_item_version=str(wi.get("version", "")),
            name=name,
            source_query=str(sq.get("name", "")),
            source_params={str(k): str(v) for k, v in (sq.get("params") or {}).items()},
            query=str(sel.get("query", "")),
            parameter_set=str(sel.get("parameter_set", "")),
            traversal_plan=str(spec.get("traversal_plan", "")),
            context_policy=str(spec.get("context_policy", "")),
            prompt=str(spec.get("prompt", "")),
            output_schema=str(spec.get("output_schema", "")),
            thinking=bool(model.get("thinking", False)),
            max_tokens=int(model.get("max_tokens", 4096)),
            source=str(spec.get("source", "")),
            sample=ids(sel.get("sample")),
            passes=tuple(Pass.from_value(p) for p in spec.get("traversal_passes") or ()),
            budget_tokens=int(spec.get("context_budget_tokens", 0)),
            pilot_targets=ids(spec.get("pilot_targets")),
        )

    def describe(self) -> str:
        """The draft as plain lines, one per step: for the chat and the save step."""
        lines = [f"Job definition {self.name or '(no name yet)'}"]
        for key, title in STEPS:
            ok, what = self.step_state(key)
            lines.append(f"{'+' if ok else '-'} {title}: {what}")
        if self.source_params:
            params = ", ".join(f"{k}={v}" for k, v in self.source_params.items())
            lines.append(f"  source query parameters: {params}")
        lines.append(f"  model: thinking {'on' if self.thinking else 'off'}, max {self.max_tokens}")
        return "\n".join(lines)

    def check_parts(self, catalog: PartsCatalog) -> list[str]:
        """References that do not resolve in ``catalog``."""
        out = []
        for _step, pairs in STEP_PARTS.items():
            for kind, attr in pairs:
                ref = getattr(self, attr)
                if not ref:
                    continue
                try:
                    catalog.resolve(kind, ref)
                except PartsError as exc:
                    out.append(str(exc))
        return out


DRAFT_FIELDS = tuple(f.name for f in fields(JobDraft))

# What a step may fill (``fill``); the job's name and notes may be given at any step.
STEP_FIELDS: dict[str, tuple[str, ...]] = {
    "selection": ("source_query", "source_params", "query", "parameter_set", "sample"),
    "traversal": ("traversal_plan", "passes"),
    "context": ("context_policy", "budget_tokens"),
    "task": ("prompt", "output_schema", "thinking", "max_tokens"),
    "pilot": ("pilot_targets",),
    "save": (),
}
ANY_STEP = ("name", "notes", "source")
_PART_FIELDS = {attr: kind for pairs in STEP_PARTS.values() for kind, attr in pairs}


def fill(
    draft: JobDraft,
    step: str,
    values: Mapping[str, Any],
    catalog: PartsCatalog,
    queries: Sequence[Any] = (),
) -> tuple[JobDraft, list[str]]:
    """A copy of ``draft`` with one step's values, checked first: (new draft, what changed).

    Part references are pinned: a bare name takes its latest version now, so the job keeps
    meaning the same part. An empty string clears a part. ``queries`` are the view source's
    named queries (``QuerySpec``); a source query must be one of them, with only its params.
    """
    if step not in STEP_FIELDS:
        raise ValueError(f"step is one of {', '.join(STEP_FIELDS)}, not {step!r}")
    allowed = (*STEP_FIELDS[step], *ANY_STEP)
    wrong = sorted(set(values) - set(allowed))
    if wrong:
        raise ValueError(f"step {step} takes {', '.join(allowed)}; not {', '.join(wrong)}")
    new: dict[str, Any] = {}
    for key, value in values.items():
        if key in _PART_FIELDS:
            ref = str(value).strip()
            new[key] = catalog.resolve(_PART_FIELDS[key], ref).ref if ref else ""
        elif key == "name":
            name = str(value).strip()
            if name:
                parse_ref(name)
            new[key] = name
        elif key == "max_tokens":
            if not isinstance(value, int) or not 256 <= value <= 65536:
                raise ValueError("max_tokens is a whole number from 256 to 65536")
            new[key] = value
        elif key == "thinking":
            new[key] = bool(value)
        elif key in ("sample", "pilot_targets"):
            new[key] = ids(value)
        elif key == "passes":
            if not isinstance(value, Sequence) or isinstance(value, str):
                raise ValueError("passes is a list of passes")
            new[key] = tuple(Pass.from_value(p) for p in value)
        elif key == "budget_tokens":
            if isinstance(value, bool) or not isinstance(value, int) or (value and value < 1000):
                raise ValueError("budget_tokens is a whole number of at least 1000 (0: none)")
            new[key] = value
        elif key == "source_params":
            new[key] = {str(k): str(v) for k, v in dict(value).items()}
        else:
            new[key] = str(value).strip()
    if "source_query" in new or "source_params" in new:
        name = new.get("source_query", draft.source_query)
        params = new.get("source_params", draft.source_params if name == draft.source_query else {})
        if name:
            spec = next((q for q in queries if q.name == name), None)
            if spec is None:
                known = ", ".join(q.name for q in queries) or "none"
                raise ValueError(f"the source has no named query {name!r} (it has: {known})")
            extra = sorted(set(params) - set(spec.params))
            if extra:
                raise ValueError(f"{name} takes {', '.join(spec.params) or 'no parameters'}")
        else:
            params = {}
        new["source_query"], new["source_params"] = name, params
    changed = [k for k, v in new.items() if getattr(draft, k) != v]
    return replace(draft, **new), changed


def save_job(
    draft: JobDraft,
    catalog: PartsCatalog,
    store: WorkItemStore,
    notes: str,
    author: str = "",
    made_with: dict[str, str] | None = None,
    based_on: str | None = None,
) -> tuple[PartVersion, Version]:
    """Save the draft as a new version of its ``job`` part beside the work item, then a new
    iteration of the work item (same body) that links it. ``based_on``: the job version it was
    reopened from (default: the latest). Nothing is written if a check fails."""
    problems = draft.problems() + draft.check_parts(catalog)
    if problems:
        raise PartsError("cannot save: " + "; ".join(problems))
    parse_ref(draft.name)  # a plain part name
    store.version(draft.work_item, draft.work_item_version or None)  # it exists
    job = catalog.save(
        "job", draft.name, draft.to_spec(), notes, "work item", author, based_on, made_with
    )
    latest = store.item(draft.work_item).iteration
    links = [x for x in (latest.meta.get("links") if latest else None) or [] if isinstance(x, dict)]
    links = [x for x in links if not (x.get("kind") == "job" and _name(x) == draft.name)]
    links.append({"kind": "job", "ref": job.ref, "note": "job definition"})
    extra: dict[str, Any] = {"links": links}
    if made_with:
        extra["made_with"] = made_with
    body = latest.body if latest else ITERATION_TEMPLATE
    version = store.add_iteration(
        draft.work_item, body, author, latest.ref if latest else None, **extra
    )
    return job, version


def draft_from_job(job: PartVersion, version: Version) -> JobDraft:
    """A saved job definition as a draft on the work item version open in the builder (a job
    from another work item or the project's parts is reused for this one)."""
    if not isinstance(job.spec, Mapping):
        raise PartsError(f"{job.ref}: its spec is not a mapping")
    try:
        draft = JobDraft.from_spec(job.name, job.spec)
    except (TypeError, ValueError, AttributeError) as exc:
        raise PartsError(f"{job.ref}: cannot read its spec: {exc}") from None
    return replace(
        draft,
        work_item=version.item_id,
        work_item_version=version.ref,
        notes=job.notes.strip(),
    )


def job_text(name: str, notes: str, spec: Any) -> str:
    """A job definition as YAML, for the preview and its diff (the saved file adds the
    envelope: version, based_on, author, created)."""
    return yaml.safe_dump(
        {"name": name, "notes": notes.strip(), "spec": spec},
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )


def linked_job(version: Version) -> str | None:
    """The job a work item version links last (``name@v<n>-<hex>``), if any."""
    jobs = [
        str(x.get("ref", ""))
        for x in version.meta.get("links") or []
        if isinstance(x, dict) and x.get("kind") == "job" and x.get("ref")
    ]
    return jobs[-1] if jobs else None


def _name(link: Mapping[str, Any]) -> str:
    return str(link.get("ref", "")).split("@", 1)[0]
