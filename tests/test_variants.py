"""Variant matrices: the file is checked, every run is planned, nothing runs."""

import subprocess

import pytest

from graphkit_core.tools import DirectTools
from graphkit_core.variants import MatrixError, load_matrix, plan
from graphkit_core.variants.matrix import summarise
from graphkit_core.variants.tools import variant_tools
from graphkit_core.work_items import WorkItemStore

MATRIX = """\
title = "importCSG fixes"
repository = "{repo}"
revision = "abc123"
repeats = 3
command = ["FreeCADCmd", "{{matrix_dir}}/import_one.py", "{{root}}", "{{input}}"]

[[variants]]
name = "base"

[[variants]]
name = "b"
patch = "patches/b.diff"
note = "obj.recompute(True)"

[inputs]
files = ["inputs/*.csg"]

[[measures]]
name = "volume"
"""


@pytest.fixture
def item(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    store = WorkItemStore(tmp_path / ".work-items")
    iid = store.create("CSG import").item_id
    d = store.root / iid / "variants"
    (d / "inputs").mkdir(parents=True)
    (d / "patches").mkdir()
    for name in ("mirror.csg", "big.csg"):
        (d / "inputs" / name).write_text("union(){}\n")
    (d / "patches" / "b.diff").write_text("--- a\n+++ b\n")
    path = d / "fixes.toml"
    path.write_text(MATRIX.format(repo=repo))
    return store, iid, path, repo


def test_a_matrix_plans_every_run(item):
    _, _, path, repo = item
    m = load_matrix(path)
    assert [v.name for v in m.variants] == ["base", "b"] and m.variants[1].revision == "abc123"
    assert [i.name for i in m.inputs] == ["big.csg", "mirror.csg"]  # sorted
    assert m.runs == 12 and m.measures == ("volume",)
    p = plan(m)
    assert len(p.runs) == 12 and p.unknown == 12 and p.worst_seconds == 12 * 300
    first = p.runs[0]
    assert (first.variant, first.input.name, first.repeat) == ("base", "big.csg", 1)
    root = repo.with_name("checkout-variants") / "base"
    assert first.argv == ("FreeCADCmd", f"{path.parent}/import_one.py", str(root), str(first.input))
    d = p.describe()
    assert d["first_runs"][0] == list(first.argv)  # no [env]: the command alone
    assert d["measures"] == ["seconds", "ok", "volume"] and d["runs"] == 12
    assert d["variants"][1] == {
        "name": "b",
        "revision": "abc123",
        "patch": str(path.parent / "patches" / "b.diff"),
        "note": "obj.recompute(True)",
    }


def test_the_dry_run_shows_each_runs_environment(item):
    _, _, path, _ = item
    text = path.read_text().replace(', "{input}"]', "]")
    path.write_text(text + '\n[env]\nCSG_INPUT = "{input}"\n')  # FreeCADCmd takes no arguments
    p = plan(load_matrix(path)).describe()
    a, b = p["first_runs"][:2]
    assert a["argv"] == b["argv"]  # the command alone reads the same for every input
    assert a["env"]["CSG_INPUT"].endswith("big.csg") and b["env"] == a["env"]  # repeat 2
    assert p["first_runs"][2]["env"]["CSG_INPUT"].endswith("big.csg")
    last = plan(load_matrix(path)).runs[-1]
    assert dict(last.env) == {"CSG_INPUT": str(last.input)}


def test_a_measure_may_be_a_time(item):
    _, _, path, _ = item
    assert load_matrix(path).timing == ()  # volume: a value
    more = (
        '\n[[measures]]\nname = "import_seconds"\n\n[[measures]]\nname = "parse"\nkind = "time"\n'
    )
    path.write_text(path.read_text() + more + '\n[[measures]]\nname = "seconds_left"\n')
    m = load_matrix(path)
    assert m.measures == ("volume", "import_seconds", "parse", "seconds_left")
    assert m.timing == ("import_seconds", "parse")  # by name, or said


AXES = """
[env]
LEGACY = "{legacy}"

[[axes]]
name = "legacy"
values = ["off", "on"]
"""


def test_axes_cross_settings_with_inputs(item):
    _, _, path, _ = item
    path.write_text(path.read_text() + AXES)
    m = load_matrix(path)
    assert m.settings() == [{"legacy": "off"}, {"legacy": "on"}] and m.runs == 2 * 2 * 2 * 3
    big = str(m.inputs[0])
    assert m.rows()[:2] == [f"{big} [legacy=off]", f"{big} [legacy=on]"]
    p = plan(m, history=[{"variant": "base", "input": big, "seconds": 5, "axes": {"legacy": "on"}}])
    assert p.known_seconds == 3 * 5 and p.unknown == 21  # only that setting has a record
    runs = p.runs
    assert [dict(r.setting) for r in runs[:4]] == [{"legacy": "off"}] * 3 + [{"legacy": "on"}]
    assert dict(runs[3].env) == {"LEGACY": "on"}
    d = p.describe()
    assert d["axes"] == {"legacy": ["off", "on"]} and d["runs"] == 24
    assert d["first_runs"][0]["setting"] == {"legacy": "off"}

    two = AXES.replace("[[axes]]", '[[axes]]\nname = "size"\nvalues = ["s", "l"]\n\n[[axes]]', 1)
    path.write_text(MATRIX.format(repo=item[3]) + two.replace('"{legacy}"', '"{legacy}-{size}"'))
    m = load_matrix(path)
    assert m.settings() == [
        {"size": "s", "legacy": "off"},
        {"size": "s", "legacy": "on"},
        {"size": "l", "legacy": "off"},
        {"size": "l", "legacy": "on"},
    ]


@pytest.mark.parametrize(
    ("axes", "message"),
    [
        (AXES.replace('"legacy"\nvalues', '"Legacy"\nvalues'), "lower case letters"),
        (AXES.replace('"legacy"\nvalues', '"repeat"\nvalues'), "a placeholder already"),
        (AXES.replace('["off", "on"]', '["on", "on"]'), "values is a list of different texts"),
        (AXES.replace('["off", "on"]', "[]"), "values is a list of different texts"),
        (AXES.replace('"{legacy}"', '"x"'), "named neither in the command nor in .env."),
        (AXES.replace("{legacy}", "{legacyy}"), "placeholders are"),
        (AXES + 'unit = "x"\n', "a table with name and values"),
    ],
)
def test_what_is_wrong_with_axes_is_said(item, axes, message):
    _, _, path, _ = item
    path.write_text(path.read_text() + axes)
    with pytest.raises(MatrixError, match=message):
        load_matrix(path)


def test_earlier_records_give_an_estimate(item):
    _, _, path, _ = item
    m = load_matrix(path)
    big = str(m.inputs[0])
    history = [
        {"variant": "base", "input": big, "seconds": 2.0},
        {"variant": "base", "input": big, "seconds": 4.0},
        {"variant": "b", "input": "elsewhere", "seconds": "x"},  # unreadable: skipped
    ]
    p = plan(m, history=history)
    assert p.known_seconds == 3 * 3.0 and p.unknown == 9
    assert any("no earlier record" in n for n in p.notes)
    assert summarise([3.0, 1.0, 2.0], "best") == 1.0
    assert summarise([3.0, 1.0, 2.0], "median") == 2.0 and summarise([], "best") is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda t: t.replace("repeats = 3", "repeats = 0"), "repeats is 1 to 100"),
        (lambda t: t.replace('"inputs/*.csg"', '"inputs/*.scad"'), "matches no file"),
        (lambda t: t.replace('"{input}"]', '"x"]'), "neither the command nor .env. names {input}"),
        (lambda t: t.replace("{root}", "{rooot}"), "placeholders are"),
        (lambda t: t.replace('name = "b"', 'name = "B fix"'), "lower case"),
        (lambda t: t.replace('name = "b"', 'name = "base"'), "names twice"),
        (lambda t: t.replace("b.diff", "c.diff"), "no patch file"),
        (lambda t: 'shell = "yes"\n' + t, "unknown keys"),
        (lambda t: t.replace("command = [", 'command = "sh -c" #['), "list of arguments"),
        (lambda t: t.replace('name = "volume"', 'name = "seconds"'), "built in"),
        (lambda t: t + 'kind = "speed"\n', "kind is one of value, time"),
        (lambda t: t + 'unit = "mm3"\n', "name, and kind if wanted"),
    ],
)
def test_what_is_wrong_is_said(item, change, message):
    _, _, path, _ = item
    path.write_text(change(path.read_text()))
    with pytest.raises(MatrixError, match=message.replace("{", r"\{").replace("}", r"\}")):
        load_matrix(path)


def test_tools_list_and_dry_run(item):
    store, iid, path, _ = item
    (path.parent / "broken.toml").write_text("repository = \n")
    tools = DirectTools(variant_tools(lambda: store))
    listed = tools.call("list_variant_matrices", {"id": iid})
    assert '"runs": 12' in listed.content and '"problem": "broken.toml: not TOML' in listed.content
    out = tools.call("plan_variants", {"id": iid, "name": "fixes"})
    assert not out.is_error and '"worst_case_seconds": 3600.0' in out.content
    assert tools.call("plan_variants", {"id": iid, "name": "nope"}).is_error
    reads = {"list_variant_matrices", "plan_variants", "variant_runs", "compare_variants"}
    assert all(s.side_effect == "read" for s in tools.specs if s.name in reads)
