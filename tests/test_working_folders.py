"""Question C, "does a module hang together the way its folders say?", on the working-graph engine.

``fixtures/working/`` holds codegraph's ``hangs-together.toml`` and the rows of one run for
``Mod/PartDesign`` (FreeCAD at d24e6c55fc, recorded 2026-12-21; codegraph@c1551fa). The numbers are
the recording's, not today's graph.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import pytest

from graphkit_core.lens import LensError, LensStore, combine, members
from graphkit_core.lens.format import loads
from graphkit_core.lens.tools import lens_tools
from graphkit_core.tools import DirectTools
from graphkit_core.working import compile_record, compile_rows, load, why, why_text
from graphkit_core.working.candidate import CandidateLens, candidate, rebuild
from graphkit_core.working.folders import folders_answer
from graphkit_core.working.grouping import BY_CHANGE, BY_LINKS, GroupingRule, group, pair_share

pytest.importorskip("networkx")

HERE = Path(__file__).parent / "fixtures" / "working"
RECORDING = json.loads((HERE / "hangs-together.Mod-PartDesign.json").read_text())


@pytest.fixture(scope="module")
def question():
    return load(HERE / "hangs-together.toml")


@pytest.fixture
def pd(question):
    return compile_record(question, RECORDING)


@pytest.fixture(scope="module")
def answered(question):
    wg = compile_record(question, RECORDING)
    return wg, folders_answer(wg)


# ---- the groupings ---------------------------------------------------------------------
def test_grouping_by_links_reproduces_the_servers_clusters(pd):
    g = group(pd.graph, pd.nodes_in("members"), BY_LINKS)
    held = defaultdict(set)
    for r in RECORDING["steps"]["files"]:
        if r["cluster"]:
            held[r["cluster"]].add(r["unit"])
    assert {frozenset(x) for x in g.named} == {frozenset(x) for x in held.values()}
    assert [len(x) for x in g.named] == [26, 21, 20, 18, 17, 14, 8, 6, 6]
    assert round(g.stability, 2) == 0.64  # as Cluster.stability says for PartDesign


def test_grouping_by_change_is_steadier(pd):
    g = group(pd.graph, pd.nodes_in("members"), BY_CHANGE)
    assert [len(x) for x in g.named] == [35, 31, 23, 14, 7, 4]
    assert g.stability > 0.85


def test_pair_share_counts_only_the_units_asked_about():
    a, b = [{"x", "y", "z"}], [{"x", "y"}, {"z"}]
    assert pair_share(a, b, {"x", "y", "z"}) == pytest.approx(1 / 3)
    assert pair_share(a, b, {"x", "y"}) == 1.0
    assert pair_share([], b, {"x"}) == 1.0


def test_a_rule_is_data_and_its_groups_go_without_touching_facts(pd):
    facts = set(pd.graph.edges)
    small = GroupingRule("tiny", {"CALLS": 1.0}, min_size=2)
    assert small.settings()["kinds"] == {"CALLS": 1.0}
    from graphkit_core.working.grouping import derive_groups

    made = derive_groups(
        pd.graph, pd.nodes_in("members"), group(pd.graph, pd.nodes_in("members"), small, 1)
    )
    assert made and all(e.rule == "tiny" for e in made)
    pd.graph.discard_derived("tiny")
    assert set(pd.graph.edges) == facts


# ---- the answer ------------------------------------------------------------------------
def test_the_folders_say_app_and_gui_the_links_say_feature_families(answered):
    _, a = answered
    across = [i.text for i in a.across]
    assert len(across) == 8
    assert across[0].startswith("by-links 1 (TaskFeatureParameters, FeatureSketchBased")
    assert "PartDesign/Gui 17, PartDesign/App 9" in across[0]
    assert [i.text for i in a.within] == [
        "by-links 9 (SegmentFunction, Shaft, ShaftDiagram): all 6 in PartDesign/WizardShaft"
    ]
    split = {i.facts["folder"]: i for i in a.split}
    assert set(split) == {"src/Mod/PartDesign/App", "src/Mod/PartDesign/Gui"}


def test_three_groupings_compared_pair_by_pair(answered):
    _, a = answered
    share = {(i.facts["from"], i.facts["to"]): i.facts["share"] for i in a.agreement}
    assert len(share) == 6
    assert share["by-change", "folders"] > 0.75  # changed together: mostly one folder
    assert share["by-links", "folders"] < 0.6  # linked together: often not
    assert share["by-links", "by-change"] < 0.3  # and the two kinds of evidence part ways


def test_the_answer_says_how_soft_and_checks_the_source(answered):
    _, a = answered
    soft = {i.facts.get("rule"): i.text for i in a.groupings if "rule" in i.facts}
    assert "64% of the pairs - soft" in soft["by-links"] and "soft" not in soft["by-change"]
    (held,) = [i for i in a.groupings if "same" in i.facts]
    assert held.facts["same"] and "the same groups (9 there, 9 here)" in held.text
    unseen = "\n".join(i.text for i in a.not_seen)
    assert unseen.startswith("98 of the module's files have no unit")
    assert "Python base classes are names in a list" in unseen
    assert "Louvain decides differently with another seed" in unseen


def test_every_item_can_say_why(answered):
    wg, a = answered
    for part in (a.groupings, a.agreement, a.within, a.across, a.split):
        for item in part:
            assert item.ids, item.text
            for i in item.ids:
                assert why(wg, i)
    g = why(wg, "group:by-links:1")
    assert g["derived"] == "by-links" and g["members"] > 26  # files, more than units
    member = "by-links:src/Mod/PartDesign/App/FeaturePad.cpp>group:by-links:1"
    w = why(wg, member)
    assert w["rule"] == "by-links" and len(w["rests_on"]) == 8
    assert all(sub["found_by"][0]["step"] == "links" for sub in w["rests_on"])
    assert "resting on" in why_text(wg, member)
    assert "\nGroups that take in several folders\n" in a.text()


# ---- the candidate lens ------------------------------------------------------------------
def test_a_candidate_lens_is_saved_rebuilt_and_says_when_it_is_stale(pd, tmp_path, question):
    g = group(pd.graph, pd.nodes_in("members"), BY_LINKS)
    lens = candidate("partdesign-by-links", pd, g, note="feature families", made="2026-12-21")
    path = lens.save(tmp_path / "lens.yaml")
    back = CandidateLens.load(path)
    assert back == lens and back.rule == BY_LINKS
    fresh = rebuild(back, pd)
    assert not fresh.stale and fresh.same and fresh.kept == 1.0
    moved = compile_record(question, {**RECORDING, "revision": "a-later-one"})
    later = rebuild(back, moved)
    assert later.stale and later.same and "the graph is at a-later-one" in later.text()
    other = compile_rows(
        question, {"module": "Mod/PartDesign", "together": 5}, RECORDING["steps"], "x"
    )
    assert any("asked with" in w for w in rebuild(back, other).why)
    with pytest.raises(ValueError, match="not a candidate lens"):
        CandidateLens.from_dict({"format": "something else"})


LENS = """
name = "PartDesign: pad and its family"
description = "One group of PartDesign's files grouped by their links"
[grouping]
candidate = "partdesign-by-links.yaml"
holding = "src/Mod/PartDesign/App/FeaturePad"
key = "freecad:{id}"
"""


@pytest.fixture
def lenses(pd, tmp_path):
    g = group(pd.graph, pd.nodes_in("members"), BY_LINKS)
    candidate("partdesign-by-links", pd, g, made="2026-12-21").save(
        tmp_path / "partdesign-by-links.yaml"
    )
    store = LensStore(tmp_path)
    store.save(LENS)
    return store, g


def test_a_lens_of_one_group_names_its_files_as_the_source_keys_them(lenses):
    store, g = lenses
    lens = store.load("PartDesign: pad and its family")
    assert lens.kind == "grouping" and lens.describe()["holding"].endswith("FeaturePad")
    m = members(lens)
    i = g.group_of()["src/Mod/PartDesign/App/FeaturePad"]
    assert m.group == i
    units = g.named[i]
    assert "freecad:src/Mod/PartDesign/App/FeaturePad.cpp" in m.uids
    assert "freecad:src/Mod/PartDesign/App/FeaturePad.h" in m.uids
    assert len(m.uids) >= len(units) and all(
        u.startswith("freecad:src/Mod/PartDesign/") for u in m.uids
    )
    about = m.about()
    assert f"Group {i + 1} of {len(g.named)}" in about and "not a fact" in about
    assert "d24e6c55fc" in about


def test_a_grouping_lens_by_number_by_file_and_combined(lenses, tmp_path):
    store, g = lenses
    by_file = loads(LENS.replace('App/FeaturePad"', 'App/FeaturePad.h"'))
    by_file = replace(by_file, folder=tmp_path)
    assert members(by_file).uids == members(store.load("PartDesign: pad and its family")).uids
    first = replace(
        loads(LENS.replace('holding = "src/Mod/PartDesign/App/FeaturePad"', "group = 1")),
        folder=tmp_path,
    )
    assert members(first).group == 0 and len(set(members(first).uids)) >= len(g.named[0])
    both = combine([members(first).uids, members(by_file).uids], "all")
    assert both == ([] if members(by_file).group else list(members(first).uids))


def test_a_grouping_lens_says_what_is_wrong(lenses, tmp_path):
    with pytest.raises(LensError, match="holding .* or group"):
        loads(LENS.replace('holding = "src/Mod/PartDesign/App/FeaturePad"', ""))
    with pytest.raises(LensError, match="with \\{id\\}"):
        loads(LENS.replace('"freecad:{id}"', '"freecad"'))
    with pytest.raises(LensError, match="one of \\[results\\]"):
        loads(LENS + '[query]\nname = "x"\n')
    far = replace(
        loads(LENS.replace('holding = "src/Mod/PartDesign/App/FeaturePad"', "group = 99")),
        folder=tmp_path,
    )
    with pytest.raises(LensError, match="not a number 99"):
        members(far)
    elsewhere = replace(loads(LENS.replace('App/FeaturePad"', 'App/Nowhere"')), folder=tmp_path)
    with pytest.raises(LensError, match="none of the"):
        members(elsewhere)
    with pytest.raises(LensError, match="candidate"):
        members(replace(loads(LENS), folder=tmp_path / "missing"))


def test_read_lens_tells_an_agent_what_a_grouping_lens_is(lenses):
    store, _ = lenses
    tools = DirectTools(lens_tools(lambda: store, lambda name: None))
    got = tools.call("read_lens", {"name": "PartDesign: pad and its family"})
    assert not got.is_error, got.content
    out = json.loads(got.content)
    assert out["kind"] == "grouping" and "candidate lens" in out["about"]
    assert out["page"][0].startswith("freecad:src/Mod/PartDesign/")


# ---- live: the shape holds on today's graph (opt-in) ---------------------------------------
URI = os.environ.get("QT_GRAPHKIT_NEO4J_URI")


@pytest.mark.live
@pytest.mark.skipif(not URI, reason="QT_GRAPHKIT_NEO4J_URI unset")
@pytest.mark.parametrize(
    "module",
    [
        "Mod/Part",
        pytest.param(
            "Gui",
            marks=pytest.mark.xfail(
                reason="codegraph's history step fails on a file with no last commit date "
                "(File.last null); passes with that fixed",
                strict=False,
            ),
        ),
    ],
)
def test_live_modules_keep_their_shape(question, module):
    from graphkit_core.source_config import command_auth
    from graphkit_core.sources import Neo4jSource
    from graphkit_core.sources.presets.codegraph import CODEGRAPH
    from graphkit_core.working import compile_live

    auth = command_auth(os.environ["QT_GRAPHKIT_NEO4J_AUTH_COMMAND"])
    source = Neo4jSource(URI, auth, CODEGRAPH)
    try:
        wg = compile_live(
            question, {"module": module}, source.read, source.revision("freecad") or ""
        )
    finally:
        source.close()
    a = folders_answer(wg)
    (held,) = [i for i in a.groupings if "same" in i.facts]
    assert held.facts["same"]  # the engine reproduces cg-structure's clusters
    assert len(a.agreement) == 6 and a.not_seen
