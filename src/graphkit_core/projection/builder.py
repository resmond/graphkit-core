"""The Job Builder panel (proposal B4): the job open in the builder as a tree, one form per
node, and its actions. The rules are the scan model's (``job_builder.scan``); this module only
describes them. The job being built is held here, in memory, one per core: every VS Code
window on the repository and Claude (``read_job_draft``, ``fill_job_step``) see the same one.

Node ids are the scan model's: ``job``, ``intent``, ``selection``, ``traversal``,
``pass:<n>``, ``context``, ``task``, ``runs``, ``dry-run``, ``pilot``. A node with a form
names it (``form = "job-node"``); the host asks for it with ``describe.form {form, facts:
{panel, node}}`` and sends the values back with ``events.submit``.

Actions: ``save`` and ``close`` on the job, ``add-pass`` on the traversal, ``move-up`` and
``remove-pass`` on a pass. Only the person saves: no tool does.

**The graph (B5).** With a presenter connected (``Graph``), selecting a node shows its part of
the job in the graph (``present``): the selection's query and sample, a pass's stops, the
pilot's targets. ``pick-in-graph`` on the selection, a pass or the pilot asks the presenter for
node ids (``present.input``); its answer (``events.input``) fills the field (``take_input``).
Without a presenter these actions are not offered and nothing is shown.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from graphkit_core.job_builder.draft import (
    DIRECTIONS,
    MAX_DEPTH,
    JobDraft,
    Pass,
    draft_from_job,
    fill,
    linked_job,
    save_job,
)
from graphkit_core.job_builder.parts import PartsCatalog, PartsError
from graphkit_core.job_builder.scan import Facts, NodeState, evaluate, save_problems
from graphkit_core.projection.forms import Choice, Field, Form
from graphkit_core.projection.session import SessionState
from graphkit_core.projection.tree import Action, Node, escape, message
from graphkit_core.work_items.store import WorkItemError, WorkItemStore

PANEL = "builder"
FORM = "job-node"
SAVE = Action(
    "save",
    "Save Job",
    "Save the job as a new version, and a new iteration of the work item that links it?",
)
CLOSE = Action("close", "Close Job", "Close the job? Changes not saved are lost.")
ADD_PASS = Action("add-pass", "Add Traversal Pass")
MOVE_UP = Action("move-up", "Move Pass Up")
REMOVE_PASS = Action("remove-pass", "Remove Pass", "Remove this pass?")
NONE = Choice("", "(none)")
PICK = Action("pick-in-graph", "Pick in Graph...")
# the node-id field of each node the graph can fill: node -> (field, what to ask)
PICKS = {
    "selection": ("sample", "Select the sample targets"),
    "pass": ("stop_at", "Select where the pass stops"),
    "pilot": ("pilot_targets", "Select 3 to 5 pilot targets"),
}


@dataclass
class Graph:
    """The presenter as the panel sees it: whether one is connected, and how to send to it."""

    connected: Callable[[], bool] = lambda: False
    present: Callable[..., None] = lambda method, **params: None


# node id -> label; each row's icon is its state (empty, filled, problem)
NODES = {
    "intent": "Intent",
    "selection": "Selection",
    "traversal": "Traversal",
    "context": "Context",
    "task": "Task",
    "runs": "Runs",
    "dry-run": "Dry run",
    "pilot": "Pilot",
}
NO_FORM = frozenset({"intent", "runs", "dry-run"})


class JobBuilder:
    """The job open in the builder, if any, and what changes it."""

    def __init__(
        self,
        store: Callable[[], WorkItemStore],
        catalog: Callable[[str], PartsCatalog],
        facts: Callable[[str], Facts],
        session: SessionState,
        author: Callable[[], str] = lambda: "",
    ) -> None:
        self.store, self._catalog, self._facts = store, catalog, facts
        self.session, self.author = session, author
        self.draft: JobDraft | None = None
        self.based_on: tuple[str, str] | None = None  # (job name, version) it was opened from
        self._lock = threading.Lock()

    def catalog(self) -> PartsCatalog:
        return self._catalog(self.draft.work_item if self.draft else "")

    def facts(self) -> Facts:
        return self._facts(self.draft.source if self.draft else "")

    def states(self) -> dict[str, NodeState]:
        if self.draft is None:
            return {}
        return evaluate(self.draft, self.facts(), self.catalog())

    # ---- changes -------------------------------------------------------------------------
    def set(self, draft: JobDraft | None, _step: str = "") -> None:
        """A new draft (from a form, an action or a tool): every host redraws."""
        with self._lock:
            self.draft = draft
        self.session.bump()

    def open(self, item_id: str) -> str:
        """Open a work item's job: the one its current version links, else a new one."""
        version = self.store().version(item_id)
        draft, self.based_on, note = JobDraft(version.item_id, version.ref), None, ""
        ref = linked_job(version)
        if ref:
            catalog = self._catalog(item_id)
            try:
                job = catalog.resolve("job", ref)
                draft = draft_from_job(job, version)
                if job.origin == "work item":
                    self.based_on = (job.name, job.version)
                note = f" with {job.ref}"
            except PartsError as exc:
                note = f"; its job {ref} could not be read ({exc})"
        self.set(draft)
        return f"Opened {version.title} in the Job Builder{note}."

    def fill(self, step: str, values: Mapping[str, Any]) -> list[str]:
        """``fill_job_step`` and the forms: check, then apply. Returns what changed."""
        if self.draft is None:
            raise ValueError("no job is open in the Job Builder")
        new, changed = fill(self.draft, step, values, self.catalog(), self.facts().queries)
        if changed:
            self.set(new, step)
        return changed

    def set_passes(self, passes: list[Pass]) -> None:
        self.fill("traversal", {"passes": [p.to_spec() for p in passes]})

    def save(self) -> str:
        draft = self.draft
        if draft is None:
            raise ValueError("no job is open in the Job Builder")
        problems = save_problems(self.states())
        if problems:
            raise ValueError("cannot save yet: " + "; ".join(problems))
        title = self.store().item(draft.work_item).title
        base = self.based_on[1] if self.based_on and self.based_on[0] == draft.name else None
        job, version = save_job(
            draft,
            self.catalog(),
            self.store(),
            draft.notes or f"Job for {title}.",
            self.author(),
            None,  # the person saves: no model made it
            base,
        )
        self.based_on = (job.name, job.version)
        self.set(replace(draft, work_item_version=version.ref))
        return f"Saved {job.ref}; work item version {version.ref} links it."


class BuilderPanel:
    id = PANEL

    def __init__(self, builder: JobBuilder, graph: Graph | None = None) -> None:
        self.builder = builder
        self.graph = graph or Graph()

    # ---- describe.tree -------------------------------------------------------------------
    def tree(self, node_id: str | None = None) -> list[Node]:
        if node_id is not None:
            raise KeyError(node_id)  # no lazy nodes
        d = self.builder.draft
        if d is None:
            return [
                message(
                    "none",
                    "No job open: on a work item, Actions... > Open in Job Builder",
                )
            ]
        states = self.builder.states()
        try:
            version = self.builder.store().version(d.work_item, d.work_item_version or None)
            about, path = version.title, str(version.path)
        except (WorkItemError, ValueError):
            about, path = d.work_item, ""
        pick = [PICK] if self.graph.connected() else []
        passes = [
            self._node(f"pass:{i}", f"Pass {i}", states, self._pass_actions(i) + pick)
            for i in range(1, len(d.passes) + 1)
        ]
        intent = self._node("intent", NODES["intent"], states)
        intent.open = path
        runs = self._node(
            "runs",
            NODES["runs"],
            states,
            children=[
                self._node("dry-run", NODES["dry-run"], states),
                self._node("pilot", NODES["pilot"], states, pick),
            ],
        )
        job = self._node(
            "job",
            f"Job: {d.name or '(no name yet)'}",
            states,
            [SAVE, CLOSE],
            children=[
                intent,
                self._node("selection", NODES["selection"], states, pick),
                self._node("traversal", NODES["traversal"], states, [ADD_PASS], passes),
                self._node("context", NODES["context"], states),
                self._node("task", NODES["task"], states),
                runs,
            ],
        )
        job.description = f"{about} · {states['job'].summary}"
        return [job]

    def _node(
        self,
        node_id: str,
        label: str,
        states: Mapping[str, NodeState],
        actions: list[Action] | None = None,
        children: list[Node] | None = None,
    ) -> Node:
        st = states[node_id]
        lines = [f"**{escape(label)}**: {escape(st.summary)}"]
        lines += [f"- ⚠ {escape(p)}" for p in st.problems]
        lines += [f"- ○ {escape(m)}" for m in st.missing]
        lines += [f"- _{escape(n)}_" for n in st.notes]
        return Node(
            node_id,
            label,
            description="" if node_id == "job" else st.summary,
            tooltip="\n".join(lines),
            state=st.state,
            form="" if node_id in NO_FORM else FORM,
            actions=actions or [],
            children=children,
            expanded=children is not None,
        )

    def _pass_actions(self, n: int) -> list[Action]:
        return ([MOVE_UP] if n > 1 else []) + [REMOVE_PASS]

    # ---- events.select -------------------------------------------------------------------
    def focus(self, node_id: str) -> dict[str, str]:
        d = self.builder.draft
        states = self.builder.states()
        if d is None or node_id not in states:
            return {}
        st = states[node_id]
        return {
            "kind": "job builder",
            "node": node_id,
            "job": d.name,
            "work_item": d.work_item,
            "state": st.state,
            "summary": st.summary,
        }

    # ---- events.action -------------------------------------------------------------------
    def action(self, node_id: str, action: str) -> dict[str, Any]:
        b = self.builder
        if b.draft is None:
            raise KeyError("no job is open")
        if node_id == "job" and action == SAVE.id:
            return {"message": b.save()}
        if node_id == "job" and action == CLOSE.id:
            b.based_on = None
            b.set(None)
            self.graph.present("present.clear")
            return {}
        if action == PICK.id:
            return self._pick(node_id)
        passes = list(b.draft.passes)
        if node_id == "traversal" and action == ADD_PASS.id:
            last = passes[-1] if passes else Pass()
            b.set_passes([*passes, Pass(last.direction, last.edge, 1)])
            return {}
        n = _pass_number(node_id, len(passes))
        if action == MOVE_UP.id and n > 1:
            passes[n - 2], passes[n - 1] = passes[n - 1], passes[n - 2]
            b.set_passes(passes)
            return {}
        if action == REMOVE_PASS.id:
            del passes[n - 1]
            b.set_passes(passes)
            return {}
        raise KeyError(f"{node_id}: no action {action!r}")

    # ---- the graph (B5) -----------------------------------------------------------------
    def _pick(self, node_id: str) -> dict[str, Any]:
        d = self.builder.draft
        kind = node_id.partition(":")[0]
        if d is None or kind not in PICKS or not self.graph.connected():
            raise KeyError(f"{node_id}: nothing to pick in the graph")
        if kind == "pass":
            _pass_number(node_id, len(d.passes))
        key, prompt = PICKS[kind]
        self.graph.present("present.input", node=node_id, key=key, kind="node-ids", prompt=prompt)
        return {"message": f"{prompt} in qt-graphkit-app, then Done in its status bar."}

    def show(self, node_id: str) -> None:
        """The person selected a node: show its part of the job in the graph, if any."""
        d = self.builder.draft
        if d is None or not self.graph.connected():
            return
        ids: tuple[str, ...] = ()
        if node_id == "selection":
            if d.source and d.source_query:
                self.graph.present(
                    "present.query",
                    source=d.source,
                    query=d.source_query,
                    params=dict(d.source_params),
                    purpose=f"job {d.name or '(no name)'}: its selection",
                )
            ids = d.sample
        elif node_id.startswith("pass:"):
            try:
                p = d.passes[_pass_number(node_id, len(d.passes)) - 1]
            except KeyError:
                return
            ids = p.stop_at or d.sample[:1]
        elif node_id == "pilot":
            ids = d.pilot_targets
        if ids:
            self.graph.present("present.select", ids=list(ids))

    def take_input(self, node_id: str, key: str, ids: list[str]) -> str:
        """The presenter's answer to ``present.input``: the ids fill the node's field."""
        d = self.builder.draft
        kind = node_id.partition(":")[0]
        if d is None or kind not in PICKS or PICKS[kind][0] != key:
            raise KeyError(f"{node_id}: no field {key!r} to fill")
        if kind == "selection":
            self.builder.fill("selection", {"sample": ids})
        elif kind == "pilot":
            self.builder.fill("pilot", {"pilot_targets": ids})
        else:
            passes = list(d.passes)
            n = _pass_number(node_id, len(passes))
            passes[n - 1] = replace(passes[n - 1], stop_at=tuple(dict.fromkeys(ids)))
            self.builder.set_passes(passes)
        return f"{len(ids)} node id(s) from the graph for {node_id}"

    # ---- describe.form and events.submit -------------------------------------------------
    def form(self, node_id: str) -> Form:
        """A node's form. Its context keeps the values it shows (``was``), so a submit made
        after someone else changed the node can be merged, or refused if both changed the same
        field (``merge``)."""
        form = self._form(node_id)
        form.context["was"] = {f.key: f.value for f in form.fields if f.kind != "readonly"}
        return form

    def merge(self, node_id: str, given: Mapping[str, Any], was: Mapping[str, Any]) -> Form:
        """The node's form now, with the fields the person changed (against ``was``) set to
        their values. Raises ValueError when someone else changed one of them meanwhile."""
        form = self._form(node_id)
        now = {f.key: f.value for f in form.fields if f.kind != "readonly"}
        mine = {
            k: str(v)
            for k, v in given.items()
            if k in now and str(v) != str(was[k] if k in was else now[k])
        }
        clash = [k for k in mine if k in was and now[k] != str(was[k])]
        if clash:
            labels = ", ".join(f.label for f in form.fields if f.key in clash)
            raise ValueError(f"changed meanwhile, by someone else: {labels}. Look again and redo")
        for f in form.fields:
            if f.key in mine:
                f.value = mine[f.key]
        return form

    def _form(self, node_id: str) -> Form:
        b, d = self.builder, self.builder.draft
        if d is None:
            raise ValueError("no job is open in the Job Builder")
        facts, catalog = b.facts(), b.catalog()
        ctx = {"panel": PANEL, "node": node_id}
        if node_id == "job":
            sources = [Choice(s, s) for s in facts.sources]
            if d.source and d.source not in facts.sources:
                sources.append(Choice(d.source, d.source, "not in the source config"))
            fields = [
                Field("name", "Job name (lower case letters, digits and dashes)", value=d.name),
                Field("notes", "What the job is for (saved with it)", value=d.notes),
                Field(
                    "source",
                    "Source: its named queries and relationship types",
                    "choice",
                    value=d.source,
                    choices=[NONE, *sources],
                ),
            ]
            return Form(FORM, "Job", fields, "Set", ctx, "menu")
        if node_id == "selection":
            fields = []
            if facts.known:
                queries = [
                    Choice(q.name, q.title or q.name, ", ".join(q.params), q.doc)
                    for q in facts.queries
                ]
                fields.append(
                    Field(
                        "source_query",
                        f"Named query of {facts.source}",
                        "choice",
                        value=d.source_query,
                        choices=[NONE, *queries],
                    )
                )
                spec = facts.query(d.source_query)
                for p in spec.params if spec else ():
                    fields.append(
                        Field(
                            f"param:{p}", f"{d.source_query}: {p}", value=d.source_params.get(p, "")
                        )
                    )
            fields += [
                _part_field("query", "Or a query part (Cypher)", "query", d.query, catalog),
                _part_field(
                    "parameter_set", "Parameter set", "parameter-set", d.parameter_set, catalog
                ),
                Field(
                    "sample",
                    "Sample targets to try (node ids, comma separated; optional)",
                    value=", ".join(d.sample),
                ),
            ]
            return Form(FORM, "Selection", fields, "Set", ctx, "menu")
        if node_id == "traversal":
            fields = [
                _part_field(
                    "traversal_plan",
                    "Traversal plan (or passes below)",
                    "traversal-plan",
                    d.traversal_plan,
                    catalog,
                )
            ]
            return Form(FORM, "Traversal", fields, "Set", ctx, "menu")
        if node_id.startswith("pass:"):
            p = d.passes[_pass_number(node_id, len(d.passes)) - 1]
            if facts.known and facts.edge_types:
                edges = [Choice(e, e) for e in facts.edge_types]
                if p.edge and p.edge not in facts.edge_types:
                    edges.append(Choice(p.edge, p.edge, "not in the source"))
                edge = Field(
                    "edge",
                    "Relationship type",
                    "choice",
                    value=p.edge,
                    choices=edges,
                    required=True,
                )
            else:
                edge = Field(
                    "edge", "Relationship type", value=p.edge, required=True, placeholder="CALLS"
                )
            fields = [
                Field(
                    "direction",
                    "Direction",
                    "choice",
                    value=p.direction,
                    choices=[Choice(x, x) for x in DIRECTIONS],
                    required=True,
                ),
                edge,
                Field(
                    "depth",
                    f"Depth (1 to {MAX_DEPTH})",
                    "number",
                    value=str(p.depth),
                    required=True,
                    min=1,
                    max=MAX_DEPTH,
                ),
                Field(
                    "stop_at",
                    "Stop at (node ids, comma separated; optional)",
                    value=", ".join(p.stop_at),
                ),
            ]
            return Form(FORM, f"Traversal pass {node_id[5:]}", fields, "Set", ctx, "menu")
        if node_id == "context":
            fields = [
                _part_field(
                    "context_policy", "Context policy", "context-policy", d.context_policy, catalog
                ),
                Field(
                    "budget_tokens",
                    "Token budget per target (at least 1000; empty: none)",
                    "number",
                    value=str(d.budget_tokens or ""),
                    min=1000,
                ),
            ]
            return Form(FORM, "Context", fields, "Set", ctx, "menu")
        if node_id == "task":
            fields = [
                _part_field("prompt", "Prompt", "prompt", d.prompt, catalog),
                _part_field(
                    "output_schema", "Output schema", "output-schema", d.output_schema, catalog
                ),
                Field(
                    "thinking",
                    "Thinking",
                    "flag",
                    value="true" if d.thinking else "false",
                    choices=[Choice("false", "Off"), Choice("true", "On")],
                ),
                Field(
                    "max_tokens",
                    "Max tokens per answer",
                    "number",
                    value=str(d.max_tokens),
                    required=True,
                    min=256,
                    max=65536,
                ),
            ]
            return Form(FORM, "Task", fields, "Set", ctx, "menu")
        if node_id == "pilot":
            fields = [
                Field(
                    "pilot_targets",
                    "Pilot targets (3 to 5 node ids, comma separated)",
                    value=", ".join(d.pilot_targets),
                )
            ]
            return Form(FORM, "Pilot", fields, "Set", ctx, "menu")
        raise ValueError(f"{node_id}: no form")

    def submit(self, node_id: str, values: Mapping[str, str]) -> str:
        """Apply a node's checked form values through the same checks as ``fill_job_step``."""
        b = self.builder
        d = b.draft
        if d is None:
            raise ValueError("no job is open in the Job Builder")
        if node_id == "job":
            changed = b.fill("save", {k: values[k] for k in ("name", "notes", "source")})
        elif node_id == "selection":
            v: dict[str, Any] = {
                "query": values["query"],
                "parameter_set": values["parameter_set"],
                "sample": values["sample"],
            }
            if "source_query" in values:
                v["source_query"] = values["source_query"]
                v["source_params"] = {
                    k[6:]: x for k, x in values.items() if k.startswith("param:") and x
                }
            changed = b.fill("selection", v)
        elif node_id == "traversal":
            changed = b.fill("traversal", {"traversal_plan": values["traversal_plan"]})
        elif node_id.startswith("pass:"):
            passes = list(d.passes)
            n = _pass_number(node_id, len(passes))
            passes[n - 1] = Pass.from_value(
                {
                    "direction": values["direction"],
                    "edge": values["edge"],
                    "depth": int(values["depth"]),
                    "stop_at": values["stop_at"],
                }
            )
            before = d.passes
            b.set_passes(passes)
            changed = [] if tuple(passes) == before else ["passes"]
        elif node_id == "context":
            budget = values["budget_tokens"]
            changed = b.fill(
                "context",
                {
                    "context_policy": values["context_policy"],
                    "budget_tokens": int(budget) if budget else 0,
                },
            )
        elif node_id == "task":
            changed = b.fill(
                "task",
                {
                    "prompt": values["prompt"],
                    "output_schema": values["output_schema"],
                    "thinking": values["thinking"] == "true",
                    "max_tokens": int(values["max_tokens"]),
                },
            )
        elif node_id == "pilot":
            changed = b.fill("pilot", {"pilot_targets": values["pilot_targets"]})
        else:
            raise ValueError(f"{node_id}: no form")
        return (
            "Changed: " + ", ".join(c.replace("_", " ") for c in changed)
            if changed
            else "No change."
        )


def _part_field(key: str, label: str, kind: str, current: str, catalog: PartsCatalog) -> Field:
    """A choice of the catalog's parts of one kind, each pinned to its latest version."""
    choices = [NONE]
    for p in catalog.parts(kind):
        try:
            v = p.latest
        except PartsError:
            continue  # a tie: list_parts reports it
        about = v.notes.strip().splitlines()[0] if v.notes.strip() else ""
        choices.append(Choice(v.ref, p.name, f"{v.version} · {p.origin}", about))
    if current and current not in {c.value for c in choices}:
        choices.append(Choice(current, current, "pinned"))
    return Field(key, label, "choice", value=current, choices=choices)


def _pass_number(node_id: str, count: int) -> int:
    kind, _, n = node_id.partition(":")
    if kind != "pass" or not n.isdigit() or not 1 <= int(n) <= count:
        raise KeyError(node_id)
    return int(n)
