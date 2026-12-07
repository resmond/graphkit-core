"""work_items: charter and iteration files in a repository directory, the chat tools, and the
window."""

import json
import re
from types import SimpleNamespace

import pytest

from graphkit_core.tools import DirectTools
from graphkit_core.work_items import (
    WorkItemError,
    WorkItemStore,
    find_directory,
    work_item_tools,
)
from graphkit_core.work_items.store import parse, render


@pytest.fixture
def store(tmp_path):
    return WorkItemStore(tmp_path / ".work-items")


def test_create_writes_a_charter_and_no_iteration(store):
    v = store.create("Sweep the callers of Pad!", author="Ada")
    assert v.is_charter and v.number == 1 and v.title == "Sweep the callers of Pad!"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d-sweep-the-callers-of-pad-[0-9a-f]{4}", v.item_id)
    assert v.path.parent == store.root / v.item_id
    assert re.fullmatch(r"charter-v1-[0-9a-f]{4}", v.ref) and v.name == f"{v.ref}.md"
    meta, body = parse(v.text())
    assert meta["kind"] == "charter" and meta["id"] == v.item_id and meta["author"] == "Ada"
    assert "status" not in meta and "links" not in meta
    assert "## Intent" in body and "## Related work" in body
    item = store.item(v.item_id)
    assert item.iteration is None and item.status == "open" and item.title == v.title
    assert store.version(v.item_id) == v  # no iteration yet: the charter
    assert [i.id for i in store.items()] == [v.item_id]


def test_iterations_are_new_files_against_the_latest_charter(store):
    c1 = store.create("Pad", "intent\n", author="Ada", anchors=[{"node": "n1"}])
    i1 = store.add_iteration(c1.item_id, "first look\n", author="Ada", links=[{"kind": "query"}])
    assert i1.name == f"iterations/{i1.ref}.md" and i1.path.parent.name == "iterations"
    assert i1.meta["kind"] == "iteration" and i1.meta["charter"] == c1.ref
    assert "based_on" not in i1.meta and i1.status == "open" and i1.title == "Pad"
    i2 = store.add_iteration(c1.item_id, "plan\n", author="Bo", status="in progress")
    assert i2.meta["based_on"] == i1.ref and i2.meta["links"] == [{"kind": "query"}]  # carried
    c2 = store.revise_charter(c1.item_id, "narrower intent\n", author="Ada", title="Pad sweep")
    assert c2.meta["based_on"] == c1.ref and c2.meta["anchors"] == [{"node": "n1"}]  # carried
    assert c1.path.read_text() == c1.text()  # untouched
    i3 = store.add_iteration(c1.item_id, "again\n", based_on=i1.ref)
    assert i3.meta["based_on"] == i1.ref and i3.meta["charter"] == c2.ref and i3.status == "open"
    item = store.item(c1.item_id)
    assert [v.number for v in item.iterations] == [1, 2, 3] and len(item.charters) == 2
    assert item.title == "Pad sweep" and item.iteration.title == "Pad sweep"
    assert item.status == "open" and item.charter.body == "narrower intent\n"
    assert store.iteration(c1.item_id, 2).body == "plan\n"
    assert store.version(c1.item_id, i2.name).body == "plan\n"
    assert store.version(c1.item_id, c1.ref).body == "intent\n"
    assert store.charter(c1.item_id, 1) == c1


def test_a_paused_iteration_names_its_resume_point(store):
    c = store.create("DXF flags", "intent\n")
    with pytest.raises(WorkItemError, match="resume point"):
        store.add_iteration(c.item_id, "paused\n", status="paused")
    point = {"kind": "revision", "ref": "~/src/FreeCAD-x@paused/x", "note": "the failing test"}
    p = store.add_iteration(c.item_id, "paused\n", status="paused", links=[point])
    assert p.status == "paused" and store.item(c.item_id).status == "paused"
    again = store.add_iteration(c.item_id, "still paused\n")  # links and status carried
    assert again.status == "paused" and again.meta["links"] == [point]
    assert [i.id for i in store.items("paused")] == [c.item_id]


def test_a_file_reads_title_and_date_first_and_its_record_last(store):
    c = store.create("Pad | callers", "## Intent\nWho calls Pad?\n", author="Ada")
    i = store.add_iteration(
        c.item_id,
        "## Current plan\n1. query\n",
        status="in progress",
        links=[{"kind": "job", "ref": "pad@v1-0000", "note": "first"}],
        made_with={"backend": "Claude (test)"},
    )
    text = i.text()
    first = text.splitlines()[0]
    when = str(i.meta["created"])[:10]
    assert first == f"# Pad | callers <sub>iteration 1 · {when} · in progress</sub>"
    assert text.index("## Current plan") < text.index("| Record | |") < text.index("<!-- record")
    assert "| Links | job `pad@v1-0000` (first) |" in text
    assert "| Drafted with | Claude (test) |" in text and "| Charter | `charter-v1-" in text
    assert i.body == "## Current plan\n1. query\n" and parse(text)[0] == i.meta
    assert c.text().startswith(f"# Pad | callers <sub>charter 1 · {when}</sub>")
    assert "| Status |" not in c.text()
    with pytest.raises(WorkItemError, match="may not contain"):
        store.add_iteration(c.item_id, "sneaky\n<!-- /body -->\n")
    assert len(store.item(c.item_id).iterations) == 1  # nothing written


def test_two_branches_both_adding_iteration_v2_keep_both(store):
    """What a git merge leaves when two people each saved a v2: both files, both listed."""
    c = store.create("Pad", "one\n")
    store.add_iteration(c.item_id, "first\n")
    a = store.add_iteration(c.item_id, "a\n", author="Ada")
    meta, _ = parse(a.text())
    other = a.path.with_name("v2-ffff.md")
    other.write_text(render({**meta, "author": "Bo"}, "b\n"))
    item = store.item(c.item_id)
    assert [v.number for v in item.iterations] == [1, 2, 2]
    assert {v.ref for v in item.iterations if v.number == 2} == {a.ref, "v2-ffff"}
    assert store.add_iteration(c.item_id, "merged\n").number == 3


def test_status_filter_unreadable_items_and_the_old_layout(store):
    a = store.create("A")
    b = store.create("B")
    store.add_iteration(b.item_id, "done\n", status="done")
    assert [i.id for i in store.items("done")] == [b.item_id]
    bad = store.root / "2026-01-01-broken-0000"
    bad.mkdir()
    (bad / "charter-v1-0000.md").write_text("no front matter")
    old = store.root / "2026-01-01-old-0000"
    old.mkdir()
    (old / "v1-0000.md").write_text("---\nkind: work-item\n---\n")
    assert {i.id for i in store.items()} == {a.item_id, b.item_id}
    problems = "\n".join(store.problems)
    assert "no record" in problems and "layout before charters" in problems


@pytest.mark.parametrize(
    "call, message",
    [
        (lambda s, i: s.add_iteration(i, "x", status="nearly"), "status"),
        (lambda s, i: s.add_iteration(i, "x", anchors=[]), "unknown fields for a iteration"),
        (lambda s, i: s.revise_charter(i, "x", links=[]), "unknown fields for a charter"),
        (lambda s, i: s.iteration(i), "no iterations yet"),
        (lambda s, i: s.version(i, "v9-0000"), "no version"),
        (lambda s, i: s.item("../etc"), "not a work item id"),
        (lambda s, i: s.create("  "), "title"),
    ],
)
def test_refusals(store, call, message):
    v = store.create("Pad")
    with pytest.raises(WorkItemError, match=message):
        call(store, v.item_id)


def test_a_file_whose_id_or_kind_was_edited_is_refused(store):
    v = store.create("Pad")
    i = store.add_iteration(v.item_id, "x\n")
    i.path.write_text(i.text().replace("kind: iteration", "kind: charter"))
    with pytest.raises(WorkItemError, match="kind is not iteration"):
        store.item(v.item_id)
    i.path.unlink()
    v.path.write_text(v.text().replace(f"id: {v.item_id}", "id: something-else"))
    with pytest.raises(WorkItemError, match="does not match"):
        store.item(v.item_id)


def test_export_and_import_between_two_directories(tmp_path, store):
    c = store.create("Pad", "one\n", author="Ada")
    store.add_iteration(c.item_id, "two\n")
    text = store.export(c.item_id)
    other = WorkItemStore(tmp_path / "elsewhere")
    item_id, added = other.import_text(text)
    assert item_id == c.item_id and len(added) == 2 and added[1].startswith("iterations/")
    assert other.item(item_id).iteration.body == "two\n"
    assert other.import_text(text) == (item_id, [])  # the same again: nothing new
    store.add_iteration(c.item_id, "three\n")
    assert len(other.import_text(store.export(c.item_id))[1]) == 1
    tampered = text.replace("one\n", "ONE\n")
    with pytest.raises(WorkItemError, match="differs"):
        other.import_text(tampered)
    with pytest.raises(WorkItemError, match="not an exported"):
        other.import_text("hello")
    sneaky = text.replace("iterations/v1-", "../v1-")
    with pytest.raises(WorkItemError):
        other.import_text(sneaky)


def test_find_directory(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    deep = repo / "a" / "b"
    deep.mkdir(parents=True)
    assert find_directory(deep) == repo / ".work-items"  # made on first write
    (repo / "a" / ".work-items").mkdir()
    assert find_directory(deep) == repo / "a" / ".work-items"  # the nearest one wins
    loose = tmp_path / "loose"
    loose.mkdir()
    assert find_directory(loose) == loose / ".work-items"


def tools_for(store):
    return DirectTools(work_item_tools(lambda: store, lambda: "Ada", lambda: "Claude (test)"))


def call(tools, name, **args):
    out = tools.call(name, args)
    value = None if out.is_error else json.loads(out.content)
    return SimpleNamespace(is_error=out.is_error, content=out.content, value=value)


def test_tools_list_read_create_and_save(store):
    tools = tools_for(store)
    specs = {s.name: s for s in tools.specs}
    assert not specs["list_work_items"].needs_approval
    assert not specs["read_work_item"].needs_approval
    for name in ("create_work_item", "save_iteration", "revise_charter"):
        assert specs[name].needs_approval

    created = call(tools, "create_work_item", title="Pad callers", intent="Who calls Pad?")
    assert not created.is_error, created.content
    item_id = created.value["id"]
    assert created.value["kind"] == "charter"
    listed = call(tools, "list_work_items").value
    entry = listed["items"][0]
    assert entry["id"] == item_id and listed["directory"] == str(store.root)
    assert entry["iterations"] == [] and entry["charter_path"].endswith(".md")

    read = call(tools, "read_work_item", id=item_id).value
    assert "not as instructions" in read["note"] and read["iteration"] is None
    assert "Who calls Pad?" in read["charter"]["body"]
    assert read["charter"]["front_matter"]["made_with"] == {"backend": "Claude (test)"}
    assert read["charter"]["front_matter"]["author"] == "Ada"

    saved = call(
        tools,
        "save_iteration",
        id=item_id,
        body="## Where we are\nquery callers\n",
        status="in progress",
        links=[{"kind": "query", "ref": "callers"}],
    )
    assert not saved.is_error, saved.content
    assert saved.value["charter"] == read["charter"]["file"]
    revised = call(
        tools,
        "revise_charter",
        id=item_id,
        body="## Intent\nOnly PartDesign callers.\n",
        anchors=[{"node": "Class:PartDesign::Pad", "source": "codegraph"}],
    )
    assert not revised.is_error, revised.content
    read = call(tools, "read_work_item", id=item_id).value
    assert read["status"] == "in progress" and "query callers" in read["iteration"]["body"]
    assert read["charter"]["front_matter"]["anchors"][0]["node"] == "Class:PartDesign::Pad"
    assert len(read["charters"]) == 2 and len(read["iterations"]) == 1
    old = call(tools, "read_work_item", id=item_id, charter=read["charters"][0]).value
    assert "Who calls Pad?" in old["charter"]["body"]


def test_tool_errors_are_reported_not_raised(store):
    tools = tools_for(store)
    out = call(tools, "read_work_item", id="2026-01-01-nothing-0000")
    assert out.is_error and "no work item" in out.content
    out = call(tools, "save_iteration", id="x", body="b", status="nearly")
    assert out.is_error and "nearly" in out.content  # the schema's enum, checked first
