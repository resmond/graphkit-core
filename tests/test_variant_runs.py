"""Variant runs: roots made from a git repository (path copies or worktrees, patch applied),
every cell run with its timeout, records kept, the comparison, and the tools around them."""

import json
import subprocess
import sys
import time

import pytest

from graphkit_core.tools import DirectTools
from graphkit_core.variants import compare as cmp
from graphkit_core.variants import runner
from graphkit_core.variants.matrix import load_matrix
from graphkit_core.variants.tools import variant_tools
from graphkit_core.work_items import WorkItemStore
from graphkit_core.work_items.materials import Materials

# The "program" under test: mod/calc.py doubles a number; the fix makes it triple.
CALC = "def f(x):\n    return 2 * x\n"
PATCH = """\
--- a/mod/calc.py
+++ b/mod/calc.py
@@ -1,2 +1,2 @@
 def f(x):
-    return 2 * x
+    return 3 * x
"""
# The command: imports calc from the variant's root and reports a measure.
SCRIPT = """\
import json, os, sys
sys.path.insert(0, os.path.join(sys.argv[1], "mod"))
import calc
x = float(open(sys.argv[2]).read()) * float(os.environ.get("FACTOR", "1"))
if x < 0:
    raise SystemExit("negative input")
assert os.path.isdir(os.environ["SCRATCH"]) and not os.listdir(os.environ["SCRATCH"])
print("MEASURE " + json.dumps({"value": calc.f(x)}))
"""


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def setup(tmp_path):
    repo = tmp_path / "repo"
    (repo / "mod").mkdir(parents=True)
    (repo / "mod" / "calc.py").write_text(CALC)
    (repo / "other.txt").write_text("not copied\n")
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one")
    store = WorkItemStore(tmp_path / ".work-items")
    iid = store.create("Calc").item_id
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    for name, value in (("one.txt", "1"), ("two.txt", "2"), ("neg.txt", "-1")):
        (inputs / name).write_text(value)
    return store, iid, repo, inputs, tmp_path / "runs"


def matrix_toml(repo, inputs, paths=True, timeout=30):
    return f"""\
title = "calc fix"
repository = "{repo}"
revision = "HEAD"
repeats = 2
timeout = {timeout}
command = ["{sys.executable}", "{{matrix_dir}}/calc/run_one.py", "{{root}}", "{{input}}"]
{'paths = ["mod"]' if paths else ""}

[env]
SCRATCH = "{{tmp}}"

[[variants]]
name = "base"

[[variants]]
name = "fix"
patch = "calc/fix.diff"
note = "triple"

[inputs]
files = ["{inputs}/*.txt"]

[[measures]]
name = "value"
"""


def tools_for(store, runs_dir):
    return DirectTools(
        variant_tools(
            lambda: store,
            lambda: Materials(store.root),
            lambda: "Ada",
            lambda: "",
            lambda: runs_dir,
        )
    )


def save(tools, iid, toml):
    out = tools.call(
        "save_variant_matrix",
        {
            "id": iid,
            "name": "calc",
            "toml": toml,
            "files": [
                {"path": "fix.diff", "text": PATCH},
                {"path": "calc/run_one.py", "text": SCRIPT},
            ],
        },
    )
    assert not out.is_error, out.content
    return json.loads(out.content)


@pytest.mark.parametrize("paths", [True, False])
def test_a_run_makes_roots_runs_cells_and_cleans_up(setup, paths):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    saved = save(tools, iid, matrix_toml(repo, inputs, paths))
    assert "problem" not in saved, saved
    assert saved["matrix"]["roots"].startswith("copies" if paths else "whole")
    m = load_matrix(store.root / iid / "variants" / "calc.toml")
    d = runner.new_run(m, iid, runs_dir)
    result = runner.execute(d)
    assert result == {**result, "state": "finished", "runs": 12, "failed": 4}
    recs = runner.records(d)
    by = {(r["variant"], r["input"].rsplit("/", 1)[-1], r["repeat"]): r for r in recs}
    assert by[("base", "two.txt", 1)]["measures"] == {"value": 4.0}
    assert by[("fix", "two.txt", 2)]["measures"] == {"value": 6.0}
    neg = by[("fix", "neg.txt", 1)]
    assert not neg["ok"] and neg["exit"] == 1 and neg["tail"][-1] == "negative input"
    meta = json.loads((d / "run.json").read_text())
    assert [v["root"] for v in meta["variants"]] == ["copy" if paths else "worktree"] * 2
    if paths:  # a copy runs on the repository's build, at the same revision here: no note
        assert meta["build"]["commit"] == meta["variants"][0]["commit"] and "notes" not in meta
    else:
        assert "build" not in meta  # a worktree is its own build
    assert not (d / "roots").exists() and not (d / "tmp").exists()  # cleaned up
    worktrees = subprocess.run(
        ["git", "-C", str(repo), "worktree", "list"], capture_output=True, text=True
    ).stdout
    assert worktrees.count("\n") == 1  # only the repository itself

    c = json.loads(tools.call("compare_variants", {"id": iid, "run": d.name}).content)
    assert c["state"] == "finished" and c["failures"] == 2
    assert [i.rsplit("/", 1)[-1] for i in c["differs"]["value"]] == ["one.txt", "two.txt"]
    assert "| `two.txt` **(differs)** | 4 | 6 |" in c["markdown"]
    assert "`fix` on `neg.txt`: negative input" in c["markdown"]


def test_axes_run_every_input_once_per_setting(setup):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    toml = matrix_toml(repo, inputs).replace(
        'SCRATCH = "{tmp}"', 'SCRATCH = "{tmp}"\nFACTOR = "{factor}"'
    )
    toml += '\n[[axes]]\nname = "factor"\nvalues = ["1", "10"]\n'
    saved = save(tools, iid, toml)
    assert "problem" not in saved, saved
    assert saved["matrix"]["runs"] == 2 * 3 * 2 * 2
    m = load_matrix(store.root / iid / "variants" / "calc.toml")
    d = runner.new_run(m, iid, runs_dir)
    result = runner.execute(d)
    assert result == {**result, "state": "finished", "runs": 24, "failed": 8}
    by = {
        (r["variant"], r["input"].rsplit("/", 1)[-1], r["axes"]["factor"]): r
        for r in runner.records(d)
    }
    assert by[("fix", "two.txt", "10")]["measures"] == {"value": 60.0}
    assert by[("base", "two.txt", "1")]["measures"] == {"value": 4.0}
    c = json.loads(tools.call("compare_variants", {"id": iid, "run": d.name}).content)
    assert "| `two.txt [factor=10]` **(differs)** | 40 | 60 |" in c["markdown"]
    assert "| `two.txt [factor=1]` **(differs)** | 4 | 6 |" in c["markdown"]
    plan = json.loads(tools.call("plan_variants", {"id": iid, "name": "calc"}).content)
    assert plan["estimate"]["runs_without_estimate"] == 0  # every setting has a record now


def _commit_fix(repo, tmp_path, factor="3"):
    """A worktree on a fix branch with one commit that changes calc (and a file outside mod)."""
    wt = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", "-b", "fix/calc", str(wt))
    (wt / "mod" / "calc.py").write_text(CALC.replace("2 * x", f"{factor} * x"))
    (wt / "other.txt").write_text("changed too\n")
    _git(wt, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "fix")
    return wt


def test_a_variant_may_be_a_commit(setup, tmp_path):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    wt = _commit_fix(repo, tmp_path)
    toml = matrix_toml(repo, inputs).replace(
        'patch = "calc/fix.diff"', f'changes = "fix/calc"\nfrom = "{wt}"'
    )
    saved = save(tools, iid, toml)
    assert "problem" not in saved, saved
    (note,) = [n for n in saved["matrix"]["notes"] if n.startswith("variant fix")]
    assert "1 file changed" in note  # within paths: other.txt is left out
    assert saved["matrix"]["variants"][1]["changes"] == "fix/calc"

    m = load_matrix(store.root / iid / "variants" / "calc.toml")
    d = runner.new_run(m, iid, runs_dir)
    kept = (d / "changes" / "fix.diff").read_text()
    assert "+    return 3 * x" in kept and "other.txt" not in kept
    meta = json.loads((d / "run.json").read_text())
    assert meta["changes"]["fix"]["from"] == str(wt)
    # the branch moves on after the run was prepared: the run keeps what it started with
    (wt / "mod" / "calc.py").write_text(CALC.replace("2 * x", "5 * x"))
    _git(wt, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "more")
    result = runner.execute(d)
    assert result["state"] == "finished", result
    two = [r for r in runner.records(d) if r["input"].endswith("two.txt") and r["variant"] == "fix"]
    assert {r["measures"]["value"] for r in two} == {6.0}

    ranged = toml.replace('changes = "fix/calc"', 'changes = "fix/calc~2..fix/calc"')
    saved = save(tools, iid, ranged)  # both commits of the branch
    (note,) = [n for n in saved["matrix"]["notes"] if n.startswith("variant fix")]
    assert "1 file changed" in note


def test_what_is_wrong_with_changes_is_said(setup, tmp_path):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    base = matrix_toml(repo, inputs)
    both = base.replace('patch = "calc/fix.diff"', 'patch = "calc/fix.diff"\nchanges = "HEAD"')
    assert "not both" in save(tools, iid, both)["problem"]
    lone = base.replace('note = "triple"', 'note = "triple"\nfrom = "/x"')
    assert "from goes with changes" in save(tools, iid, lone)["problem"]
    wt = _commit_fix(repo, tmp_path)
    (wt / "other.txt").write_text("only outside\n")
    _git(wt, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "outside")
    outside = base.replace('patch = "calc/fix.diff"', f'changes = "fix/calc"\nfrom = "{wt}"')
    saved = save(tools, iid, outside)
    assert any("changes nothing within mod" in n for n in saved["matrix"]["notes"])
    m = load_matrix(store.root / iid / "variants" / "calc.toml")
    with pytest.raises(runner.RunError, match="changes nothing"):
        runner.new_run(m, iid, runs_dir)
    assert not list((runs_dir / iid).iterdir())  # nothing half made is left
    unknown = base.replace('patch = "calc/fix.diff"', 'changes = "no-such-branch"')
    saved = save(tools, iid, unknown)
    assert any("no-such-branch" in n for n in saved["matrix"]["notes"])


def test_the_build_a_copy_runs_on_is_recorded(setup, tmp_path):
    _, _, repo, inputs, _ = setup
    path = tmp_path / "m" / "calc.toml"
    (path.parent / "calc").mkdir(parents=True)
    (path.parent / "calc" / "fix.diff").write_text(PATCH)
    path.write_text(matrix_toml(repo, inputs))
    first = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    (repo / "other.txt").write_text("moved on\n")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "two")
    m = load_matrix(path)
    build = runner.build_info(m)
    assert build["path"] == str(repo) and build["commit"] != first  # the repository, at HEAD
    made = [{"name": "base", "commit": first}, {"name": "fix", "commit": first}]
    (note,) = runner.build_notes(build, made)
    assert f"is at {build['commit'][:10]}" in note and "variants base, fix are at" in note
    assert runner.build_notes(build, [{"name": "base", "commit": build["commit"]}]) == []

    cmake = tmp_path / "build"  # a CMake build directory names its source
    cmake.mkdir()
    (cmake / "CMakeCache.txt").write_text(f"X:BOOL=ON\nCMAKE_HOME_DIRECTORY:INTERNAL={repo}\n")
    path.write_text(f'build = "{cmake}"\n' + matrix_toml(repo, inputs))
    m = load_matrix(path)
    assert m.build == cmake
    assert runner.build_info(m) == {
        "path": str(cmake),
        "source": str(repo),
        "commit": build["commit"],
    }
    elsewhere = tmp_path / "plain"
    elsewhere.mkdir()
    (unknown,) = runner.build_notes({"path": "x", "source": str(elsewhere), "commit": None}, made)
    assert "unknown" in unknown
    meta = {"matrix": "calc", "build": build, "notes": [note]}
    text = cmp.markdown(cmp.compare([], ["base"], ["x"], []), ["base"], ["x"], meta)
    assert f"- Build: `{repo}` at {build['commit'][:10]}" in text
    assert f"- **Note:** {note}" in text


def test_a_patch_that_does_not_apply_fails_the_run_and_says_why(setup):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    save(tools, iid, matrix_toml(repo, inputs))
    (repo / "mod" / "calc.py").write_text("def f(x):\n    return x\n")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "two")
    d = runner.new_run(load_matrix(store.root / iid / "variants" / "calc.toml"), iid, runs_dir)
    result = runner.execute(d)
    assert result["state"] == "failed" and "does not apply" in result["error"]
    assert not (d / "roots").exists()


def test_the_run_uses_the_matrix_it_was_started_with(setup):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    save(tools, iid, matrix_toml(repo, inputs))
    m = load_matrix(store.root / iid / "variants" / "calc.toml")
    d = runner.new_run(m, iid, runs_dir)
    (store.root / iid / "variants" / "calc" / "fix.diff").write_text("garbage\n")  # later edit
    assert runner.execute(d)["state"] == "finished"


def test_timeouts_and_stop(setup, tmp_path):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    toml = matrix_toml(repo, inputs, timeout=0.5).replace("repeats = 2", "repeats = 1")
    save(tools, iid, toml)
    slow = store.root / iid / "variants" / "calc" / "run_one.py"
    # a wrapper whose child would outlive it: the whole group must go
    slow.write_text(
        "import subprocess, sys, time\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "time.sleep(30)\n"
    )
    m = load_matrix(store.root / iid / "variants" / "calc.toml")
    d = runner.new_run(m, iid, runs_dir)
    calls = {"n": 0}

    def stopped():
        calls["n"] += 1
        return calls["n"] > 2

    result = runner.execute(d, stopped=stopped)
    recs = runner.records(d)
    assert result["state"] == "stopped" and len(recs) == 2
    assert all(r["timed_out"] and not r["ok"] for r in recs)
    assert all(r["seconds"] < 5 for r in recs)
    for _ in range(30):  # killing is asynchronous: give it a moment
        left = subprocess.run(["pgrep", "-f", "time.sleep\\(30\\)"], capture_output=True)
        if not left.stdout:
            break
        time.sleep(0.1)
    assert not left.stdout, "a timed-out run's child is still running"


def test_tools_start_follow_and_keep(setup):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    save(tools, iid, matrix_toml(repo, inputs))
    later = json.loads(
        tools.call("run_variants", {"id": iid, "name": "calc", "when": "later"}).content
    )
    assert not later["started"] and later["command"][-1].endswith(later["run"])
    out = tools.call("run_variants", {"id": iid, "name": "calc"})
    assert not out.is_error, out.content
    run = json.loads(out.content)["run"]
    for _ in range(200):
        runs = json.loads(tools.call("variant_runs", {"id": iid, "name": "calc"}).content)["runs"]
        mine = next(r for r in runs if r["run"] == run)
        if mine["state"] != "running":
            break
        time.sleep(0.05)
    assert mine["state"] == "finished" and mine["done"] == "12/12", mine
    assert next(r for r in runs if r["run"] == later["run"])["state"] == "prepared"
    kept = tools.call(
        "keep_variant_comparison", {"id": iid, "run": run, "summary": "the fix triples"}
    )
    assert not kept.is_error, kept.content
    mats = Materials(store.root).list(iid)
    assert len(mats) == 1 and "## value" in mats[0].text() and mats[0].meta["tags"] == ["variants"]
    plan = json.loads(tools.call("plan_variants", {"id": iid, "name": "calc"}).content)
    assert plan["estimate"]["runs_without_estimate"] == 0  # the finished run's records
    specs = {s.name: s for s in variant_tools(lambda: store, lambda: Materials(store.root))}
    assert specs["run_variants"].needs_approval and specs["run_variants"].side_effect == "run"
    assert specs["save_variant_matrix"].needs_approval
    assert not specs["compare_variants"].needs_approval


def test_matrix_files_stay_in_the_matrix_folder(setup):
    store, iid, repo, inputs, runs_dir = setup
    tools = tools_for(store, runs_dir)
    for bad in ("../x.py", "/etc/x", "calc/../../x"):
        out = tools.call(
            "save_variant_matrix",
            {"id": iid, "name": "calc", "toml": "x = 1", "files": [{"path": bad, "text": ""}]},
        )
        assert out.is_error and "without '..'" in out.content, bad
    out = tools.call("save_variant_matrix", {"id": iid, "name": "calc", "toml": "repository = 1"})
    assert not out.is_error and "problem" in json.loads(out.content)


def test_compare_counts_only_successful_repeats():
    recs = [
        {"variant": "a", "input": "x", "ok": True, "seconds": 2.0, "measures": {"v": 1}},
        {"variant": "a", "input": "x", "ok": True, "seconds": 1.0, "measures": {"v": 1}},
        {"variant": "b", "input": "x", "ok": False, "seconds": 0.1, "exit": 1, "tail": ["boom"]},
        {"variant": "b", "input": "x", "ok": True, "seconds": 3.0, "measures": {"v": 1}},
    ]
    c = cmp.compare(recs, ["a", "b"], ["x"], ["v"], "best")
    assert c["tables"]["seconds"]["x"] == {"a": "1", "b": "3 (1 failed)"}
    assert c["tables"]["ok"]["x"] == {"a": "2/2", "b": "1/2"}
    assert "v" not in c["differs"] and c["differs"]["ok"] == ["x"]
    assert c["failures"] == [{"variant": "b", "input": "x", "error": "boom"}]


def test_times_are_not_marked_when_they_differ():
    recs = [
        {"variant": "a", "input": "x", "ok": True, "seconds": 2.0, "measures": {"t": 1.0, "v": 1}},
        {"variant": "b", "input": "x", "ok": True, "seconds": 2.5, "measures": {"t": 1.3, "v": 2}},
    ]
    c = cmp.compare(recs, ["a", "b"], ["x"], ["t", "v"], "best", timing=["t"])
    assert c["differs"] == {"v": ["x"]}  # the time t differs too, as times do
    assert "t" in cmp.compare(recs, ["a", "b"], ["x"], ["t", "v"])["differs"]  # unless said
