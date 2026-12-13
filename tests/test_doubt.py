"""Doubt as stated reasons (D41): who counts as another opinion, what they answer differently,
what is wrong with the evidence, the order of a list, and the steps of a guided review."""

import json
import os

import pytest

from graphkit_core.exhibit import Checkouts, ExhibitError
from graphkit_core.lens import (
    Results,
    Steps,
    beside,
    doubt_page,
    doubts,
    evidence_lines,
    first_evidence,
    member_page,
    most_doubtful,
    opinions,
    result_exhibit,
)
from graphkit_core.lens.doubt import STATIC, maker_of, model_name

FILE = "src/a.cpp"


def rec(uid="f", model="m1", prompt="p1", job="j", evidence=("src/a.cpp:12",), **answer):
    provenance = {"job": job, "revision": "v1-0-gaaaaaaa"}
    if model == "static":
        provenance |= {"route": "static-flow", "tool": "flow"}
    elif model:
        provenance |= {"model": model, "prompt": f"{prompt}.md", "prompt_sha": prompt}
    full = {"changes": ["x"], "directness": "direct", "summary": "s", "confidence": "high"}
    full |= answer
    if evidence is not None:
        full["evidence"] = list(evidence)
    return {
        "uid": uid,
        "qname": f"N::{uid}",
        "file": FILE,
        "line": 10,
        "end": 20,
        "answer": full,
        "provenance": provenance,
    }


@pytest.fixture
def make(tmp_path):
    def make(name, *records, at=0):
        folder = tmp_path / "runs" / name
        folder.mkdir(parents=True)
        path = folder / "records.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        os.utime(path, (at, at))
        return Results(folder, tmp_path / "reviews")

    return make


def test_one_opinion_a_model_and_one_for_the_static_analyses(make):
    picked = make("picked", rec())
    others = [
        picked,
        make("looks-like-m9", rec(model="m2"), at=1),  # its name is not trusted
        make("m2-later", rec(model="m2", prompt="p2"), at=9),  # another prompt: not taken
        make("m3-old", rec(model="m3", prompt="p2"), at=1),
        make("m3-new", rec(model="m3", prompt="p3"), at=2),  # none with p1: the latest
        make("own-again", rec(model="m1", prompt="p2")),  # the same model: not another opinion
        make("static-1", rec(model="static"), at=1),
        make("static-2", rec(model="static"), at=2),
        make("other-job", rec(model="m4", job="k")),
        make("other-nodes", rec(uid="g", model="m5")),
        make("says-nothing", rec(model="")),
        make("mixed", rec(model="m6"), rec(uid="g", model="m7")),
    ]
    found, left_out = opinions(picked, others)
    assert [(o.name, o.results.name) for o in found] == [
        ("m2", "looks-like-m9"),
        ("m3", "m3-new"),
        (STATIC, "static-2"),
    ]
    assert left_out == ["mixed", "says-nothing"]
    assert found[0].title == "m2, p1 (looks-like-m9)"
    assert found[2].title == "static analysis (static-2)"


def test_a_static_collection_has_the_models_as_other_opinions(make):
    picked = make("static", rec(model="static", evidence=None))
    found, _ = opinions(picked, [make("m", rec()), make("static-b", rec(model="static"))])
    assert [o.name for o in found] == ["m1"]
    assert doubts(picked, "f", found).evidence == ()  # this one gives no evidence lines


def test_model_names():
    assert model_name("/a/b/Big-Model-Q4-00001-of-00004.gguf") == "Big-Model-Q4"
    assert model_name("small:9b-ctx16k") == "small:9b-ctx16k"
    assert model_name("org/name") == "name"


def test_what_the_others_answer_differently(make):
    picked = make("picked", rec(changes=["x", "y"]))
    others = [
        make("a", rec(model="a", changes=["y", "x"], summary="other words", confidence="low")),
        make("b", rec(model="b", changes=[], directness="none", more="unasked")),
        make("c", rec(uid="g", model="c"), rec(model="c") | {"answer": None}),
        make("d", rec(uid="g", model="d"), rec(uid="h", model="d")),
    ]
    found, _ = opinions(picked, others)
    assert [o.name for o in found] == ["a", "b", "c"]  # d answered for none of the same
    d = doubts(picked, "f", found)
    assert [o.opinion.name for o in d.agreeing] == ["a"]  # an order and a summary say nothing
    (b,) = d.differing
    assert [(x.field, x.ours, x.theirs) for x in b.differences] == [
        ("changes", ["x", "y"], []),
        ("directness", "direct", "none"),
    ]
    assert d.silent[0].silent == "gave no usable answer"
    page = doubt_page(d, ["odd one"])
    assert "b answers differently" in page and "| Changes | nothing | x, y |" in page
    assert "**Says the same:** a. That is not proof" in page
    assert "c gave no usable answer." in page and "odd one" in page
    assert "confidence" not in page.lower()


def test_an_opinion_from_another_revision_says_so(make):
    theirs = rec(model="b", directness="none")
    theirs["provenance"]["revision"] = "v1-9-gbbbbbbb"
    picked = make("picked", rec())
    found, _ = opinions(picked, [make("b", theirs)])
    d = doubts(picked, "f", found)
    assert d.others[0].other_revision == "v1-9-gbbbbbbb"
    assert "judged at another revision, bbbbbbb" in doubt_page(d)


def test_what_is_wrong_with_the_evidence(make):
    lines = ["src/a.cpp:12-14", "src/a.cpp:13:5", "src/a.cpp:21", "src/b.cpp:12", "there <b>"]
    res = make("picked", rec(evidence=lines), rec("none", evidence=()))
    e = evidence_lines(res.records["f"])
    assert [(x.first, x.last, x.inside) for x in e] == [
        (12, 14, True),
        (13, 13, True),
        (21, 21, False),
        (12, 12, False),
        (0, 0, False),
    ]
    assert doubts(res, "f", []).evidence == (
        "Its evidence src/a.cpp:21 is outside the function.",
        "Its evidence src/b.cpp:12 is outside the function.",
        "Its evidence 'there <b>' is not a place in a file.",
    )
    assert "<b>" not in doubt_page(doubts(res, "f", []))
    assert "no line of code" in doubts(res, "none", []).evidence[0]


def test_an_answer_that_finds_nothing_needs_no_line(make):
    res = make("picked", rec(changes=[], directness="none", evidence=()))
    assert doubts(res, "f", []).evidence == ()


def test_the_most_doubtful_first(make):
    uids = ["a", "b", "c", "d"]
    picked = make("picked", *(rec(u) for u in uids[:3]), rec("d", evidence=()))
    m2 = make("m2", rec("a", "m2"), rec("b", "m2"), rec("c", "m2", directness="none"))
    m3 = make("m3", rec("b", "m3", directness="none"), rec("c", "m3", directness="none"))
    found, _ = opinions(picked, [m2, m3])
    assert most_doubtful(picked, uids, found) == ["c", "b", "d", "a"]
    assert most_doubtful(picked, uids, []) == ["d", "a", "b", "c"]  # equal ones keep their order
    assert most_doubtful(picked, ["elsewhere", "a"], found) == ["a", "elsewhere"]


def test_the_page_without_other_opinions(make):
    picked = make("picked", rec())
    d = doubts(picked, "f", [])
    assert "there is no other collection of this job" in doubt_page(d)
    assert "all are unticked" in doubt_page(d, unticked=2)
    page = member_page(picked, "f", doubt=doubt_page(d))
    assert page.index("The model's answer") < page.index("### Doubt") < page.index("Your review")
    same, _ = opinions(picked, [make("m2", rec(model="m2"))])
    assert "does not make the claim right" in doubt_page(doubts(picked, "f", same))
    assert maker_of(make("empty", *[])) is None


def test_the_steps_open_the_doubt_after_the_code():
    s = Steps()
    s.choose("a")
    assert s.step == "claim" and not s.may_doubt and s.why_not
    assert not s.show_doubt() and s.step == "claim"
    s.code_shown("b")  # another one's code does not count
    assert not s.may_doubt
    s.code_shown("a")
    assert s.step == "code" and s.show_doubt() and s.step == "doubt"
    s.choose("a")
    assert s.step == "doubt"  # the same one keeps its step
    s.choose("c", no_code="there is no checkout")
    assert s.step == "claim" and s.show_doubt()  # nothing to look at: not locked for ever
    s.choose("a")
    assert s.step == "code"  # seen before, the doubt folded again
    s.choose(None)
    assert not s.may_doubt


def test_the_collections_beside_the_picked_one(make, tmp_path):
    picked = make("picked", rec())
    make("m2", rec(model="m2"))
    (tmp_path / "runs" / "broken").mkdir()
    (tmp_path / "runs" / "broken" / "records.jsonl").write_text("{not json\n")
    (tmp_path / "runs" / "no-run").mkdir()
    found, left_out = opinions(picked, beside(picked))
    assert [o.name for o in found] == ["m2"] and left_out == []


def test_an_answer_as_an_exhibit(make, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.cpp").write_text("".join(f"line {n}\n" for n in range(1, 41)))
    lines = ["src/a.cpp:14", "src/a.cpp:12-13", "src/a.cpp:30", "src/a.cpp:99", "src/b.cpp:3"]
    here = rec(evidence=[*lines, "src/a.cpp:14"]) | {"line": 10, "end": 20}
    here["provenance"] |= {"revision": "", "project": "demo"}
    res = make("picked", here, rec("nowhere") | {"file": ""})
    files = Checkouts({"demo": tmp_path})
    ex = result_exhibit(res, "f", files)
    assert (ex.title, ex.origin.uid, str(ex.origin.lines)) == ("N::f", "f", "lines=10-20")
    assert [(str(s.place), s.role, s.why) for s in ex.shades] == [
        ("lines=14", "evidence", ""),
        ("lines=12-13", "evidence", ""),
        ("lines=30", "evidence", "outside the function"),
    ]
    assert str(first_evidence(ex)) == "lines=12-13"
    with pytest.raises(ExhibitError, match="does not say where"):
        result_exhibit(res, "nowhere", files)
    with pytest.raises(ExhibitError, match="no checkout"):
        result_exhibit(res, "f", Checkouts({}))
