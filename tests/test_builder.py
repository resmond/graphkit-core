"""The scan model's rules and the Job Builder panel (proposal B4)."""

import json

import pytest

from graphkit_core import sidecar
from graphkit_core.job_builder.draft import JobDraft, Pass, fill, linked_job
from graphkit_core.job_builder.parts import PartsCatalog, project_places
from graphkit_core.job_builder.scan import Facts, evaluate, save_problems
from graphkit_core.projection.builder import BuilderPanel, JobBuilder
from graphkit_core.projection.session import SessionState
from graphkit_core.rpc.client import Client, ClientError
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings
from graphkit_core.sources.protocol import QuerySpec
from graphkit_core.work_items import WorkItemStore

FACTS = Facts(
    "codegraph",
    True,
    (QuerySpec("callers", "Callers", ("symbol",)), QuerySpec("overview")),
    ("CALLS", "OVERRIDES"),
    ("demo", "codegraph"),
)


@pytest.fixture
def project(tmp_path):
    store = WorkItemStore(tmp_path / ".work-items")
    item = store.create("Explain Pad's overrides", author="Ada").item_id
    store.add_iteration(item, "## Plan\n", "Ada")
    catalog = PartsCatalog(project_places(store.root, item))
    prompt = catalog.save("prompt", "explain", {"text": "Give the method and why."}, "Explains.")
    schema = catalog.save(
        "output-schema", "finding", {"type": "object", "required": ["method", "why"]}, "A finding."
    )
    return store, item, catalog, prompt, schema


def test_a_new_draft_is_empty_not_wrong(project):
    store, item, catalog, _, _ = project
    d = JobDraft(item, store.version(item).ref)
    states = evaluate(d, FACTS, catalog)
    assert list(states)[:3] == ["job", "intent", "selection"]
    assert states["intent"].state == "filled"
    assert {k: s.state for k, s in states.items() if s.problems} == {}
    assert states["selection"].state == "empty" and states["task"].state == "empty"
    assert save_problems(states) == [
        "no job name",
        "no targets chosen",
        "no prompt and no output schema",
    ]


def test_selection_rules(project):
    store, item, catalog, _, _ = project
    catalog.save("query", "callers-of", {"cypher": "MATCH (n) RETURN n"}, "Q.")
    d = JobDraft(item, "v1", source_query="callers")
    sel = evaluate(d, FACTS, catalog)["selection"]
    assert sel.problems == ["callers needs symbol"]
    d.source_params = {"symbol": "Pad"}
    assert evaluate(d, FACTS, catalog)["selection"].state == "filled"
    d.query = "callers-of"
    assert "not both" in evaluate(d, FACTS, catalog)["selection"].problems[0]
    d.query, d.source_query = "", "nope"
    assert evaluate(d, FACTS, catalog)["selection"].problems == [
        "codegraph has no named query 'nope'"
    ]
    # without facts the rule says what it could not check, and does not guess
    unknown = evaluate(d, Facts(problem="the job names no source"), catalog)["selection"]
    assert unknown.problems == [] and "not checked" in unknown.notes[0]


def test_passes_task_and_pilot_rules(project):
    store, item, catalog, prompt, schema = project
    d = JobDraft(item, "v1", "pad", "callers", {"symbol": "Pad"})
    d.passes = (Pass("up", "CALLS", 2), Pass("down", "INHERITS", 1), Pass())
    d.prompt, d.output_schema = prompt.ref, schema.ref
    d.pilot_targets = ("a", "b")
    states = evaluate(d, FACTS, catalog)
    assert states["pass:1"].state == "filled"
    assert states["pass:2"].problems == ["codegraph has no relationship type 'INHERITS'"]
    assert states["pass:3"].state == "empty"
    assert states["task"].state == "filled"  # the prompt names method and why
    assert states["pilot"].problems == ["a pilot runs on 3 to 5 targets, not 2"]
    assert "a pass has no relationship type" in save_problems(states)
    catalog.save("prompt", "explain", {"text": "Just explain."}, "Shorter.")
    d.prompt = "explain"  # its latest version no longer names the schema's fields
    assert "does not name method, why" in evaluate(d, FACTS, catalog)["task"].problems[0]


def test_new_fields_round_trip_and_fill(project):
    store, item, catalog, prompt, schema = project
    d = JobDraft(item, "v1", "pad", source="codegraph", sample=("x",), budget_tokens=6000)
    d.passes = (Pass("up", "CALLS", 2, ("stop",)),)
    spec = d.to_spec()
    assert spec["source"] == "codegraph" and spec["selection"]["sample"] == ["x"]
    assert spec["traversal_passes"] == [
        {"direction": "up", "edge": "CALLS", "depth": 2, "stop_at": ["stop"]}
    ]
    assert JobDraft.from_spec("pad", spec) == d
    d2, changed = fill(
        d, "traversal", {"passes": [{"direction": "down", "edge": "x", "depth": 1}]}, catalog
    )
    assert changed == ["passes"] and d2.passes == (Pass("down", "x", 1),)
    d3, _ = fill(d2, "pilot", {"pilot_targets": "a, b, a, c"}, catalog)
    assert d3.pilot_targets == ("a", "b", "c")
    for bad in ({"passes": [{"depth": 9}]}, {"passes": "x"}):
        with pytest.raises(ValueError):
            fill(d, "traversal", bad, catalog)
    with pytest.raises(ValueError, match="at least 1000"):
        fill(d, "context", {"budget_tokens": 10}, catalog)


@pytest.fixture
def builder(project, tmp_path):
    store, item, catalog, _, _ = project
    session = SessionState(store.root, tmp_path / "state")
    b = JobBuilder(
        lambda: store,
        lambda i: PartsCatalog(project_places(store.root, i or None)),
        lambda source: FACTS if source == "codegraph" else Facts(sources=FACTS.sources),
        session,
        lambda: "Ada",
    )
    return b, BuilderPanel(b)


def test_panel_tree_forms_and_actions(project, builder):
    store, item, _, prompt, schema = project
    b, panel = builder
    assert panel.tree()[0].id == "none"
    b.open(item)
    job = panel.tree()[0]
    assert (
        job.id == "job"
        and job.form == "job-node"
        and [a.id for a in job.actions] == ["save", "close"]
    )
    kids = [n.id for n in job.children]
    assert kids == ["intent", "selection", "traversal", "context", "task", "runs"]
    assert job.children[0].open.endswith(".md") and not job.children[0].form

    form = panel.form("job")
    assert [f.key for f in form.fields] == ["name", "notes", "source"]
    panel.submit("job", form.values({"name": "pad-overrides", "source": "codegraph"}))
    sel = panel.form("selection")
    assert [f.key for f in sel.fields][:1] == ["source_query"]
    panel.submit("selection", sel.values({"source_query": "callers"}))
    sel = panel.form("selection")  # the query's parameters are asked now
    assert "param:symbol" in [f.key for f in sel.fields]
    panel.submit("selection", sel.values({"source_query": "callers", "param:symbol": "Pad"}))
    assert b.draft.source_params == {"symbol": "Pad"}

    panel.action("traversal", "add-pass")
    panel.action("traversal", "add-pass")
    p2 = panel.form("pass:2")
    edge = next(f for f in p2.fields if f.key == "edge")
    assert edge.kind == "choice" and [c.value for c in edge.choices] == ["CALLS", "OVERRIDES"]
    panel.submit("pass:2", p2.values({"edge": "OVERRIDES", "depth": "3", "direction": "down"}))
    panel.action("pass:2", "move-up")
    assert [p.edge for p in b.draft.passes] == ["OVERRIDES", ""]
    panel.action("pass:2", "remove-pass")
    with pytest.raises(ValueError, match="Depth"):
        panel.form("pass:1").values({"depth": "9"})

    task = panel.form("task")
    prompt_field = next(f for f in task.fields if f.key == "prompt")
    assert prompt_field.choices[1].value == prompt.ref  # pinned to the latest version
    panel.submit(
        "task", task.values({"prompt": prompt.ref, "output_schema": schema.ref, "thinking": "true"})
    )
    assert b.draft.thinking

    msg = panel.action("job", "save")["message"]
    assert msg.startswith("Saved pad-overrides@v1-")
    latest = store.version(item)
    assert (
        linked_job(latest).startswith("pad-overrides@v1-")
        and b.draft.work_item_version == latest.ref
    )
    panel.action("job", "close")
    b.open(item)  # reopens the job the latest version links
    assert b.draft.name == "pad-overrides" and b.draft.passes == (Pass("down", "OVERRIDES", 3),)
    assert panel.focus("pass:1")["kind"] == "job builder"


def test_save_is_refused_until_ready(project, builder):
    _, item, _, _, _ = project
    b, panel = builder
    b.open(item)
    with pytest.raises(ValueError, match="cannot save yet: no job name"):
        panel.action("job", "save")


@pytest.fixture
def core(project, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    store = project[0]
    c = sidecar.Core(store.root, Settings(author="Ada"), tmp_path / "state")
    c.server = SocketServer(c.dispatcher, str(c.work_items_dir))
    c.server.start()
    yield c
    c.server.stop()


def test_builder_over_the_link(core, project):
    _, item, _, _, _ = project
    with Client(core.server.socket_name, core.dispatcher.token, timeout=5) as c:
        names = {t["name"] for t in c.call("tools.list", initiator="host-agent")}
        assert "fill_job_step" not in names  # offered to Claude only while a job is open
        out = c.call(
            "events.action", panel="workItems", node=f"item:{item}", action="open-in-builder"
        )
        assert out["show"] == "builder" and "Opened" in out["message"]
        tree = c.call("describe.tree", panel="builder")["nodes"]
        assert tree[0]["id"] == "job" and tree[0]["form"] == "job-node"
        form = c.call("describe.form", form="job-node", facts={"panel": "builder", "node": "job"})
        assert form["mode"] == "menu"
        src = next(f for f in form["fields"] if f["key"] == "source")
        assert [x["value"] for x in src["choices"]] == ["", "demo"]  # built in; no config here
        out = c.call(
            "events.submit",
            form="job-node",
            context=form["context"],
            values={"name": "pad", "source": "demo"},
        )
        assert out["message"] == "Changed: name, source"
        form = c.call("describe.form", form="job-node", facts={"panel": "builder", "node": "job"})
        with pytest.raises(ClientError, match="not one of the choices"):
            c.call(
                "events.submit",
                form="job-node",
                context=form["context"],
                values={"name": "pad", "source": "nope"},
            )
        names = {t["name"] for t in c.call("tools.list", initiator="host-agent")}
        assert "fill_job_step" in names
        # Claude fills the same draft through its tool
        got = c.tool(
            "fill_job_step",
            {"step": "pilot", "pilot_targets": ["a", "b", "c"]},
            initiator="host-agent",
        )
        assert not got["is_error"], got
        draft = json.loads(c.tool("read_job_draft", {}, initiator="host-agent")["content"])
        assert draft["source"] == "demo" and draft["nodes"]["pilot"]["state"] == "filled"
        assert draft["nodes"]["selection"]["missing"] == ["no targets chosen"]
        sel = c.call(
            "describe.form", form="job-node", facts={"panel": "builder", "node": "selection"}
        )
        assert sel["fields"][0]["key"] == "source_query"  # the demo source is described offline


def test_a_stale_submit_is_merged_or_refused(core, project):
    _, item, _, _, _ = project
    core.builder.open(item)
    with Client(core.server.socket_name, core.dispatcher.token, timeout=5) as c:
        facts = {"panel": "builder", "node": "job"}
        form = c.call("describe.form", form="job-node", facts=facts)
        assert form["context"]["was"] == {"name": "", "notes": "", "source": ""}
        # Claude names the job meanwhile; the person, on the old form, sets only the notes
        c.tool("fill_job_step", {"step": "save", "name": "by-claude"}, initiator="host-agent")
        out = c.call(
            "events.submit",
            form="job-node",
            context=form["context"],
            values={"name": "", "notes": "Why.", "source": ""},
        )
        assert out["message"] == "Changed: notes"
        assert core.builder.draft.name == "by-claude"  # kept, not overwritten with the old value
        with pytest.raises(ClientError, match="changed meanwhile, by someone else: Job name"):
            c.call(
                "events.submit",
                form="job-node",
                context=form["context"],
                values={"name": "mine", "notes": "", "source": ""},
            )
