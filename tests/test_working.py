"""The working-graph engine on a recorded run, on small hand-made rows, and (opt-in) live.

``fixtures/working/`` holds codegraph's question ``change-execute.toml`` and the rows of one run
for ``PartDesign::Pad`` (FreeCAD at d24e6c55fc, recorded 2026-12-21; codegraph@ed2d0fb,
question as of codegraph@ac382c7). The graph is reloaded every night: these numbers are the
recording's, not today's.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.working import (
    ABOUT,
    USES,
    WOULD_NOTICE,
    StepsError,
    answer,
    compile_record,
    compile_rows,
    load,
    parse,
    why,
    why_text,
)
from graphkit_core.working.derive import is_about, short_name

HERE = Path(__file__).parent / "fixtures" / "working"
PAD = "PartDesign::Pad"
PAD_EXECUTE = "freecad:c:@N@PartDesign@S@Pad@F@execute#"
POCKET_EXECUTE = "freecad:c:@N@PartDesign@S@Pocket@F@execute#"


@pytest.fixture(scope="module")
def question():
    return load(HERE / "change-execute.toml")


@pytest.fixture
def pad(question):
    return compile_record(
        question, json.loads((HERE / "change-execute.PartDesign-Pad.json").read_text())
    )


# ---- derived edges in the model ----------------------------------------------------------
def test_a_derived_edge_names_its_rule_and_goes_without_touching_facts():
    g = Graph()
    for i in "abc":
        g.add_node(Node(i, "T"))
    g.add_edge(Edge("ab", "R", "a", "b"))
    g.add_edge(Edge("bc", "R", "b", "c"))
    g.add_edge(Edge("ac", "R2", "a", "c", rule="chain", rests_on=["ab", "bc"]))
    g.add_edge(Edge("ca", "R3", "c", "a", rule="other", rests_on=("ac",)))
    assert g.edges["ac"].derived and g.edges["ac"].rests_on == ("ab", "bc")
    assert not g.edges["ab"].derived
    assert g.discard_derived("chain") == 1
    assert set(g.edges) == {"ab", "bc", "ca"}
    assert g.discard_derived() == 1
    assert set(g.edges) == {"ab", "bc"}


def test_an_edge_resting_on_others_must_name_its_rule():
    with pytest.raises(ValueError, match="names no rule"):
        Edge("x", "R", "a", "b", rests_on=("y",))


# ---- the form --------------------------------------------------------------------------
def test_the_question_reads_and_says_its_steps(question):
    assert [s.id for s in question.steps] == [
        "execute", "calls", "shared", "types", "inside", "writes", "tests", "history",
    ]  # fmt: skip
    assert question.given({"type": PAD}) == {"type": PAD, "few": 5}
    with pytest.raises(StepsError, match="give"):
        question.given({})


def test_an_input_from_a_later_step_is_refused():
    raw = {
        "id": "q",
        "inputs": {},
        "step": [
            {"id": "a", "ask": "", "inputs": {"x": "b.y"}, "cypher": "RETURN $x AS y",
             "nodes": [{"key": "y", "label": "L"}], "limits": []},
        ],
    }  # fmt: skip
    with pytest.raises(StepsError, match="not from before"):
        parse(raw)


# ---- compilation -----------------------------------------------------------------------
def test_the_steps_compile_into_one_graph_with_where_each_part_came_from(pad):
    assert pad.revision == "weekly-2026.12.09-185-gd24e6c55fc"
    runs = f"RUNS:{PAD}>{PAD_EXECUTE}"
    assert pad.found_by[runs] == ["execute", "types"]  # one edge, found by two steps
    assert pad.graph.edges[runs].properties["inherited"] is False  # kept when found again
    assert pad.found_by[PAD_EXECUTE][0] == "execute"
    assert pad.graph.node(PAD_EXECUTE).label == "PartDesign::Pad::execute"
    assert {n.id for n in pad.nodes_of("types", "DocumentObjectType")} == {
        PAD, "PartDesign::Pocket",
    }  # fmt: skip


# ---- the answer for Pad ------------------------------------------------------------------
def test_pad_has_two_halves(pad):
    a = answer(pad)
    first, second = a.halves
    assert (first.function, first.types, first.tests) == (PAD_EXECUTE, (PAD,), 78)
    assert second.name == "PartDesign::FeatureExtrude::buildExtrusion"
    assert (second.types, second.tests) == ((PAD, "PartDesign::Pocket"), 82)


def test_pad_affects_pocket_and_three_functions_of_its_own(pad):
    a = answer(pad)
    kinds: dict[str, list[str]] = {}
    for i in a.affected:
        kinds.setdefault(i.facts["kind"], []).append(i.text)
    assert kinds["type"] == ["PartDesign::Pocket: its recompute runs PartDesign::Pocket::execute"]
    assert kinds["shared"] == [
        "PartDesign::FeatureExtrude::buildExtrusion, also called by PartDesign::Pocket::execute"
    ]
    assert [t.split(": ")[0].rsplit("::")[-1] for t in kinds["own"]] == [
        "computeDirection", "generateSingleExtrusionSide", "updateProperties",
    ]  # fmt: skip
    (counted,) = [i for i in a.affected if i.facts["kind"] == "counted"]
    assert counted.facts["count"] == 52 and "Base::Console, 1,369 callers" in counted.text
    assert "writes Part::Feature::Shape" in kinds["writes"]


def test_pad_would_be_noticed_by_its_own_tests_first(pad):
    a = answer(pad)
    about = [i for i in a.would_notice if i.facts["strength"] == ABOUT]
    files = [i.text.split("(")[1].split(")")[0] for i in about]
    assert files.count("TestPad.py") == 14 and files.count("Pad.cpp") == 1
    first = [i for i in a.would_notice if i.facts["function"] == PAD_EXECUTE]
    assert sum(len(i.ids) for i in first) == 78
    later = [i for i in a.would_notice if i not in first]
    assert sum(len(i.ids) for i in later) == 4  # create a Pocket, no Pad
    assert all("Pocket" in i.text and "buildExtrusion" in i.text for i in later)


def test_pad_who_knows_and_what_is_not_seen(pad):
    a = answer(pad)
    assert [i.ids[0] for i in a.who_knows] == [
        "src/Mod/PartDesign/App/FeatureExtrude.cpp", "src/Mod/PartDesign/App/FeaturePad.cpp",
    ]  # fmt: skip
    assert a.who_knows[1].text.startswith(
        "src/Mod/PartDesign/App/FeaturePad.cpp: 104 commits, 27 authors"
    )
    unseen = "\n".join(i.text for i in a.not_seen)
    assert "the Pad command creates a Pad that way" in unseen
    assert "no test reaches it over CALLS" in unseen
    assert "History is per file" in unseen
    assert unseen.count("A virtual call leads") == 1  # said by two steps, shown once
    assert "has no commits and no date" in unseen  # the history step's second limit


def test_a_file_with_no_last_commit_date_is_no_date_not_a_fault(question):
    # codegraph@ac382c7: history gives last = null for a file the history pass does not read
    record = json.loads((HERE / "change-execute.PartDesign-Pad.json").read_text())
    for row in record["steps"]["history"]:
        row["last"] = None
    a = answer(compile_record(question, record))
    assert a.who_knows and all("last" not in i.text for i in a.who_knows)
    assert a.who_knows[1].text.startswith("src/Mod/PartDesign/App/FeaturePad.cpp: 104 commits")


def test_every_item_can_say_why_it_is_there(pad):
    a = answer(pad)
    for part in (a.affected, a.would_notice, a.who_knows, a.not_seen):
        for item in part:
            assert item.ids, item.text
            for i in item.ids:
                assert why(pad, i)
    edge = a.would_notice[0].ids[0]
    w = why(pad, edge)
    assert w["rule"] == WOULD_NOTICE and w["properties"]["strength"] == ABOUT
    assert [sub["edge"].split(" -")[1].split("->")[0] for sub in w["rests_on"]] == [
        "CREATES",
        "RUNS",
    ]
    assert w["rests_on"][0]["found_by"][0]["step"] == "tests"
    assert "resting on" in why_text(pad, edge)


def test_test_names_are_short_beside_their_file(pad):
    from graphkit_core.working.answer import test_name

    assert test_name("Mod.PartDesign.PartDesignTests.TestPad.TestPad.testBoxCase") == (
        "TestPad.testBoxCase"
    )
    assert test_name("PadTest_X_Test::TestBody") == "PadTest_X_Test::TestBody"
    assert test_name("plain") == "plain"
    texts = [i.text for i in answer(pad).would_notice]
    assert "TestPad.testBoxCase (TestPad.py): about Pad" in texts


def test_the_answer_is_plain_data_with_a_text_form(pad):
    a = answer(pad)
    json.dumps(a.to_dict())
    text = a.text()
    for part in ("Affected", "Would notice", "Who knows", "Not seen"):
        assert f"\n{part}\n" in text
    assert "82 tests" in text and "weekly-2026.12.09-185-gd24e6c55fc" in text


def test_asking_again_derives_afresh_and_leaves_facts(pad):
    facts = {i for i, e in pad.graph.edges.items() if not e.derived}
    answer(pad)
    answer(pad)
    derived = [e for e in pad.graph.edges.values() if e.derived]
    assert {e.rule for e in derived} == {WOULD_NOTICE}
    assert len({(e.source, e.target) for e in derived}) == len(derived)
    pad.graph.discard_derived()
    assert set(pad.graph.edges) == facts


# ---- would notice: its strengths ---------------------------------------------------------
@pytest.mark.parametrize(
    ("file", "about"),
    [
        ("src/Mod/PartDesign/PartDesignTests/TestPad.py", True),
        ("tests/src/Mod/PartDesign/App/Pad.cpp", True),
        ("x/test_pad.py", True),
        ("x/PadTest.cpp", True),
        ("x/TestPadding.py", False),
        ("x/TestPocket.py", False),
    ],
)
def test_a_test_is_about_a_type_when_its_file_is_named_after_it(file, about):
    assert is_about(file, PAD) is about
    assert short_name("a.b.Pad") == "Pad"


# ---- an inherited execute(), and nothing to follow ---------------------------------------
def _rows(inherited: bool) -> dict:
    run = "X::Base::execute" if inherited else "X::Cut::execute"
    return {
        "execute": [{"type": "X::Cut", "function": run, "name": run, "file": "b.cpp", "line": 1,
                     "inherited": inherited}],
        "calls": [], "shared": [], "inside": [], "writes": [],
        "types": [{"function": run, "type": t} for t in ("X::Cut", "X::Fuse")],
        "tests": [{"test": "t1", "name": "t1", "file": "TestFuse.py", "line": 1, "type": "X::Fuse"},
                  {"test": "t2", "name": "t2", "file": "TestCut.py", "line": 1, "type": "X::Cut"}],
        "history": [],
    }  # fmt: skip


def test_an_inherited_execute_is_said_and_followed_to_its_other_types(question):
    a = answer(compile_rows(question, {"type": "X::Cut"}, _rows(True), "r1"))
    assert a.halves[0].types == ("X::Cut", "X::Fuse")
    unseen = [i.text for i in a.not_seen]
    assert unseen[0].startswith("X::Cut has no execute() of its own: it inherits X::Base::execute")
    assert "(X::Fuse)" in unseen[0]
    strengths = {i.facts["strength"] for i in a.would_notice}
    assert strengths == {ABOUT}  # TestCut.py and TestFuse.py are each about their type
    assert any("Step history found nothing" in t for t in unseen)


def test_a_type_with_nothing_to_follow_says_so(question):
    rows = {s.id: [] for s in question.steps}
    a = answer(compile_rows(question, {"type": "X::Nope"}, rows, "r1"))
    assert not a.affected and not a.halves and not a.would_notice
    assert a.not_seen[0].text.startswith("Could not follow X::Nope")
    assert not any("found nothing" in i.text for i in a.not_seen)


def test_uses_is_weaker_than_about(question):
    rows = _rows(False)
    rows["tests"][0]["file"] = rows["tests"][1]["file"] = "TestOther.py"
    a = answer(compile_rows(question, {"type": "X::Cut"}, rows, "r1"))
    assert {i.facts["strength"] for i in a.would_notice} == {USES}


# ---- live: the shape holds on today's graph (opt-in) ---------------------------------------
URI = os.environ.get("QT_GRAPHKIT_NEO4J_URI")


@pytest.mark.live
@pytest.mark.skipif(not URI, reason="QT_GRAPHKIT_NEO4J_URI unset")
@pytest.mark.parametrize("type_name", [PAD, "Part::Cut"])
def test_live_answers_keep_their_shape(question, type_name):
    from graphkit_core.source_config import command_auth
    from graphkit_core.sources import Neo4jSource
    from graphkit_core.sources.presets.codegraph import CODEGRAPH
    from graphkit_core.working import compile_live

    auth = command_auth(os.environ["QT_GRAPHKIT_NEO4J_AUTH_COMMAND"])
    source = Neo4jSource(URI, auth, CODEGRAPH)
    try:
        wg = compile_live(
            question, {"type": type_name}, source.read, source.revision("freecad") or ""
        )
    finally:
        source.close()
    a = answer(wg)
    assert a.halves and a.halves[0].tests > 0 and a.who_knows
    inherited = any("has no execute() of its own" in i.text for i in a.not_seen)
    assert inherited is (type_name == "Part::Cut")


# ---- the form: parts, and a link's type from a column ------------------------------------
def test_each_step_names_its_part_and_a_wrong_one_is_refused(question):
    assert [s.part for s in question.steps] == [
        "subject", "reach", "shared", "shared", "reach", "reach", "tests", "history",
    ]  # fmt: skip
    raw = {
        "id": "q", "inputs": {"x": {"ask": ""}},
        "step": [{"id": "a", "ask": "", "part": "nonsense", "inputs": {"x": "inputs.x"},
                  "cypher": "RETURN $x AS y", "nodes": [{"key": "y", "label": "L"}], "limits": []}],
    }  # fmt: skip
    with pytest.raises(StepsError, match="part must be one of"):
        parse(raw)


def test_a_link_takes_its_type_from_a_column():
    raw = {
        "id": "q", "inputs": {},
        "step": [
            {"id": "n", "ask": "", "inputs": {}, "cypher": "RETURN 1 AS k",
             "nodes": [{"key": "k", "label": "F"}], "limits": []},
            {"id": "l", "ask": "", "inputs": {}, "cypher": "RETURN 1",
             "nodes": [], "links": [{"from": "a", "to": "b", "type": {"column": "kind"}}],
             "limits": []},
        ],
    }  # fmt: skip
    q = parse(raw)
    assert q.step("l").columns == {"a", "b", "kind"}
    links = [{"a": "x", "b": "y", "kind": k} for k in ("CALLS", "READS")]
    rows = {"n": [{"k": "x"}, {"k": "y"}], "l": links}
    wg = compile_rows(q, {}, rows, "r")
    assert sorted(e.type for e in wg.edges_of("l")) == ["CALLS", "READS"]
    bad = {**raw, "step": [raw["step"][0], {**raw["step"][1], "links": [
        {"from": "a", "to": "b", "type": {"col": "kind"}}]}]}  # fmt: skip
    with pytest.raises(StepsError, match="a link's type is a name"):
        parse(bad)
