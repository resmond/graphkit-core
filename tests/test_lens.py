"""Lenses (D26): a results collection with its reviews, lens files, membership, combining, and
the lens tools."""

import json

import pytest

from graphkit_core.lens import (
    FindingPage,
    LensError,
    LensStore,
    Results,
    ResultsError,
    combine,
    combined_page,
    find_run,
    lens_page,
    members,
    runs_in,
)
from graphkit_core.lens.format import loads
from graphkit_core.lens.results import matches, same_revision
from graphkit_core.lens.tools import lens_tools
from graphkit_core.review.kinds import FINDING
from graphkit_core.review.steps import Walk
from graphkit_core.source_config import ConfigError, neo4j_entry
from graphkit_core.tools import DirectTools

REV = "weekly-2026.12.02-17-gcbe00e709f"


def record(uid, mutates, directness="direct", confidence="high", answer=True):
    return {
        "uid": uid,
        "qname": f"App::{uid}",
        "file": "src/App/Document.cpp",
        "line": 2,
        "end": 3,
        "answer": {
            "mutates": mutates,
            "directness": directness,
            "conditional": "always",
            "summary": f"{uid} does things",
            "evidence": ["src/App/Document.cpp:2"],
            "confidence": confidence,
        }
        if answer
        else None,
        "problems": [] if answer else ["no_json"],
        "provenance": {
            "job": "dag-mutation",
            "prompt_sha": "p1",
            "pack_sha": "k1",
            "revision": REV,
        },
    }


@pytest.fixture
def run(tmp_path):
    d = tmp_path / "runs" / "2026-12-06-dag-mutation"
    d.mkdir(parents=True)
    recs = [
        record("add", ["objects"]),
        record("link", ["links"], confidence="medium"),
        record("touch", ["recompute-state"], directness="indirect"),
        record("ctor", ["links", "recompute-state"]),
        record("lost", [], answer=False),
    ]
    (d / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    scored = [  # a hand check's verdicts
        {"uid": "add", "verdict": "accepted", "corrected": {}, "at": "2026-12-07T23:00:00+00:00"},
        {"uid": "ctor", "verdict": "rejected", "corrected": {}, "at": "2026-12-07T23:00:00+00:00"},
        {
            "uid": "link",
            "verdict": "corrected",
            "corrected": {"conditional": "some-paths"},
            "at": "2026-12-07T23:00:00+00:00",
        },
    ]
    (d / "review.jsonl").write_text("".join(json.dumps(r) + "\n" for r in scored))
    return d


def test_a_results_collection_with_its_reviews(run):
    res = Results(run)
    assert res.job == "dag-mutation" and len(res.records) == 5
    assert [res.state(u) for u in ("add", "link", "touch", "ctor")] == [
        "accepted",
        "corrected",
        "unreviewed",
        "rejected",
    ]
    assert res.fields("link")["conditional"] == "some-paths"  # the correction wins
    assert res.records["link"].answer["conditional"] == "always"  # the run is unchanged
    assert res.counts() == {"unreviewed": 1, "accepted": 1, "rejected": 1, "corrected": 1}
    assert res.precision() == {"reviewed": 3, "strict": 0.333, "lenient": 0.667}
    over = res.overlay("link", revision="cbe00e709f1234")
    assert over["dag-mutation.conditional"] == "some-paths"
    assert over["dag-mutation.review"] == "corrected" and over["dag-mutation.stale"] is False
    assert res.overlay("add", revision="0123456")["dag-mutation.stale"] is True
    assert "dag-mutation.stale" not in res.overlay("add")  # the graph's revision unknown


def test_selecting_by_fields_and_review(run):
    res = Results(run)
    assert res.select() == ["add", "link"]  # verdicts exist: accepted (or corrected) only
    assert res.select(review="any") == ["add", "link", "touch", "ctor"]  # "lost": no answer
    assert res.select(review="not-rejected") == ["add", "link", "touch"]
    assert res.select({"mutates": "links"}, "any") == ["link", "ctor"]  # a list holds a value
    assert res.select({"mutates": {"in": ["objects", "recompute-state"]}}, "any") == [
        "add",
        "touch",
        "ctor",
    ]
    assert res.select({"confidence": {"ne": "high"}}, "any") == ["link"]
    assert res.select({"directness": "direct", "conditional": "some-paths"}) == ["link"]
    with pytest.raises(ResultsError, match="review is one of"):
        res.select(review="maybe")
    assert matches({"mutates": {"contains": "recompute"}}, {"mutates": ["recompute-state"]})
    assert same_revision(REV, "cbe00e709f") and not same_revision(REV, "abc1234")


def test_reviewing_writes_a_record_and_the_latest_wins(run, tmp_path):
    res = Results(run)
    lines = ["// one", "void Document::touch()", "{", "}"]
    out = res.review(
        "touch",
        "accepted",
        note="via a callee",
        reviewer="Ada Lovelace",
        source_lines=lambda file, rev: lines,
        at="2026-12-08T10:00:00+00:00",
    )
    assert out["anchor"]["snippet_sha"] and out["revision"] == REV and out["prompt_sha"] == "p1"
    written = run / "reviews" / "dag-mutation" / "2026-12-08-ada-lovelace.jsonl"
    assert json.loads(written.read_text())["verdict"] == "accepted"
    assert res.state("touch") == "accepted"
    res.review("add", "rejected", reviewer="Ada", at="2026-12-08T11:00:00+00:00")
    assert Results(run).state("add") == "rejected"  # newer than the hand check's verdict
    with pytest.raises(ResultsError, match="only for, verdict corrected"):
        res.review("add", "accepted", corrected={"directness": "indirect"})
    with pytest.raises(ResultsError, match="fields the answer does not have"):
        res.review("add", "corrected", corrected={"colour": "red"})
    with pytest.raises(ResultsError, match="not in"):
        res.review("nobody", "accepted")
    elsewhere = tmp_path / "annotations" / "reviews"
    shared = Results(run, elsewhere)
    shared.review("ctor", "corrected", {"mutates": ["links"]}, at="2026-12-08T12:00:00+00:00")
    assert (elsewhere / "dag-mutation").is_dir() and Results(run, elsewhere).state("ctor") == (
        "corrected"
    )
    assert Results(run).state("ctor") == "rejected"  # that folder is the source's, not the run's


def test_lens_files(run):
    lens = loads(
        """
name = "DAG mutators"
tags = ["dag"]
[results]
run = "2026-12-06-dag-mutation"
where = { directness = "direct" }
"""
    )
    assert lens.kind == "results" and lens.where == {"directness": "direct"}
    assert loads('name = "q"\n[query]\nname = "callers"\nargs = {name = "x"}\n').args == {
        "name": "x"
    }
    for text, message in [
        ('name = "x"\n', "one of them"),
        ('name = "x"\n[results]\nrun = "r"\n[query]\nname = "q"\n', "one of them"),
        ('name = ""\n[query]\nname = "q"\n', "name: a non-empty string"),
        ('name = "x"\ncolour = 1\n[query]\nname = "q"\n', "unknown keys"),
        ('name = "x"\n[results]\nrun = "r"\nreview = "all"\n', "results.review: one of"),
        ('name = "x"\n[results]\nrun = "r"\nwhere = { a = { near = 1 } }\n', "one operator"),
        ('name = "x"\n[results]\nwhere = {}\n', "results.run"),
        ("name = ", "not TOML"),
    ]:
        with pytest.raises(LensError, match=message):
            loads(text)


def test_membership_and_combining(run):
    folders = [run.parent]
    lens = loads('name = "d"\n[results]\nrun = "2026-12-06-dag-mutation"\nreview = "any"\n')
    m = members(lens, lambda name: Results(find_run(name, folders)))
    assert m.uids == ("add", "link", "touch", "ctor") and m.review == "any"
    q = loads('name = "q"\n[query]\nname = "callers"\n')
    seen = []
    m2 = members(q, run_query=lambda name, args: seen.append(name) or ["touch", "add", "touch"])
    assert m2.uids == ("touch", "add") and seen == ["callers"]
    with pytest.raises(LensError, match="no source open"):
        members(q)
    assert combine([m.uids, m2.uids]) == ["add", "touch"]  # in every lens
    assert combine([m2.uids, ["x"]], "any") == ["touch", "add", "x"]
    assert combine([]) == []
    with pytest.raises(LensError, match="combine"):
        combine([["a"]], "some")
    assert find_run(str(run)) == run
    with pytest.raises(ResultsError, match="there are: 2026-12-06-dag-mutation"):
        find_run("other", folders)
    with pytest.raises(ResultsError, match="names no results folder"):
        find_run("other")
    assert runs_in(folders) == [run]


def test_lens_store(tmp_path):
    store = LensStore(tmp_path / "lenses", also=[tmp_path / "shared"])
    path = store.save('name = "DAG mutators"\n[query]\nname = "callers"')
    assert path.name == "dag-mutators.toml" and store.names() == ["dag-mutators"]
    with pytest.raises(LensError, match="exists"):
        store.save('name = "DAG mutators"\n[query]\nname = "other"')
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "bad.toml").write_text("name = 1")
    (tmp_path / "shared" / "dag-mutators.toml").write_text('name = "shared one"\n[query]\nname="x"')
    entries = store.entries()
    assert entries[0]["file"] == "bad" and "error" in entries[0]
    assert store.load("DAG mutators").query == "callers"  # the work items' own wins
    with pytest.raises(LensError, match="no lens"):
        store.load("nothing")


def test_the_lens_tools(run, tmp_path):
    store = LensStore(tmp_path / "lenses")
    folders = [run.parent]
    tools = DirectTools(
        lens_tools(
            lambda: store,
            lambda name: Results(find_run(name, folders)),
            lambda: runs_in(folders),
            author=lambda: "Ada",
        )
    )

    def call(tool, /, **args):
        out = tools.call(tool, args)
        assert not out.is_error, out.content
        return json.loads(out.content)

    saved = call(
        "save_lens",
        toml='name = "Direct"\n[results]\nrun = "2026-12-06-dag-mutation"\n'
        'where = { directness = "direct" }\nreview = "not-rejected"\n',
    )
    assert saved["lens"]["run"] == "2026-12-06-dag-mutation"
    listed = call("list_lenses")
    assert listed["results"] == ["2026-12-06-dag-mutation"] and listed["lenses"][0]["file"] == (
        "direct"
    )
    read = call("read_lens", name="direct")
    assert read["members"] == 2 and [p["uid"] for p in read["page"]] == ["add", "link"]
    assert read["page"][1]["review"] == "corrected" and read["precision"]["reviewed"] == 3
    one = call("read_result", run="2026-12-06-dag-mutation", uid="link")
    assert one["fields"]["conditional"] == "some-paths" and one["answer"]["conditional"] == (
        "always"
    )
    reviewed = call(
        "review_result", run="2026-12-06-dag-mutation", uid="touch", verdict="rejected", note="no"
    )
    assert reviewed["recorded"]["reviewer"] == "Ada" and reviewed["counts"]["rejected"] == 2
    assert call("read_lens", name="direct", offset=1)["page"][0]["uid"] == "link"
    specs = {s.name: s for s in tools.specs}
    assert {s.group for s in specs.values()} == {"lenses"}
    assert specs["review_result"].needs_approval and specs["save_lens"].effect == "write"
    assert specs["read_lens"].effect == "read" and not specs["read_lens"].needs_approval


def test_a_source_names_its_results_and_reviews():
    base = {"uri": "bolt://x", "auth_command": "true", "preset": "codegraph"}
    e = neo4j_entry("c", {**base, "results": "~/runs", "reviews": "~/reviews"})
    assert e.results[0].name == "runs" and e.reviews.name == "reviews"
    assert neo4j_entry("c", base).results == () and neo4j_entry("c", base).reviews is None
    with pytest.raises(ConfigError, match="results is a folder"):
        neo4j_entry("c", {**base, "results": 3})


def test_anchor_lines_come_from_the_projects_checkout(run, tmp_path):
    import subprocess

    from graphkit_core.lens.results import git_source_lines

    repo = tmp_path / "checkout"
    (repo / "src" / "App").mkdir(parents=True)
    (repo / "src" / "App" / "Document.cpp").write_text("// one\nvoid f()\n{\n}\n")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "one"]):
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
            check=True,
        )
    sha = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    lines = git_source_lines({"freecad": repo}, "freecad")
    assert lines("src/App/Document.cpp", f"weekly-1-g{sha[:10]}")[1] == "void f()"
    assert lines("src/App/missing.cpp", sha) is None
    assert git_source_lines({"openscad": repo}, "freecad") is None
    assert git_source_lines({"*": repo}, "freecad") is not None


def test_overlay_values_and_memberships(run, tmp_path):
    from graphkit_core.lens import memberships, overlay_values

    res = Results(run)
    values = overlay_values([res], revision="weekly-2026.12.09-3-gabcdef1234")
    assert set(values) == {"add", "link", "touch", "ctor"}  # "lost" has no answer
    assert values["link"]["dag-mutation.conditional"] == "some-paths"  # corrected
    assert values["add"]["dag-mutation.review"] == "accepted"
    assert values["add"]["dag-mutation.stale"] is True
    assert set(overlay_values([res], uids=["add", "nope"])) == {"add"}
    store = LensStore(tmp_path / "lenses")
    store.save(
        'name = "DAG mutators"\n[results]\nrun = "2026-12-06-dag-mutation"\n'
        'where = { directness = "direct" }\nreview = "not-rejected"\n'
    )
    found, problems = memberships(
        ["dag-mutators", "missing"], store, lambda n: Results(run.parent / n)
    )
    assert found["dag-mutators"] == {"add", "link"}
    assert found["missing"] == frozenset() and problems[0].startswith("lens missing:")


# ---- the page the panel shows ------------------------------------------------------------


def test_the_pages_say_what_the_lens_and_the_member_are(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    recs = [record("add_one", ["objects"]), record("link", ["links"])]
    (run / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    res = Results(run, tmp_path / "reviews")
    page = lens_page("Mutators", "Changes the *graph*", 2, res)
    assert "## Mutators" in page and r"\*graph\*" in page and "| Not reviewed yet | 2 |" in page
    assert "right as they stood" not in page  # nothing reviewed: no share
    res.review("add_one", "corrected", {"mutates": ["links"]}, "seen <b>it</b>", "Ada")
    page = "".join(
        FindingPage(res, "add_one", Walk(at=s, kind=FINDING), str, stale=True).page()
        for s in FINDING.steps
    )
    assert "App::add_one" in page and "another revision" in page
    assert "| Mutates | **links** (the model said: objects) |" in page
    assert "by Ada" in page and "&lt;b&gt;it" in page
    assert r"- [src/App/Document\.cpp:2](ev:lines:2)" in page  # opens the code there
    assert "Its own confidence" in page
    assert "100% counting" in lens_page("M", "", 2, res)
    assert "in all of them" in combined_page(["A", "B"], 1, "all")


def test_a_hosts_tag_is_in_the_verdict_and_in_the_spoken_log(run, tmp_path):
    from graphkit_core.talk import SpokenLog

    res, log = Results(run), SpokenLog(tmp_path / "spoken.jsonl")
    res.extra = log.extra = {"play_pen": True}
    assert res.review("touch", "accepted", reviewer="Ada")["play_pen"] is True
    log.add("Hello", "Hello", "silent", {})
    assert json.loads(log.path.read_text())["play_pen"] is True
