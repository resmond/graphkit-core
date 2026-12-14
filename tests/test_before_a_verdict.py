"""What stands beside a verdict (D44): the claim in one line, the rule it is judged by, verdicts on
similar claims, and judging again."""

import hashlib
import json

import pytest

from graphkit_core.exhibit.page import event_of
from graphkit_core.lens import (
    FindingPage,
    Results,
    alike,
    claim_line,
    rule_of,
    rule_page,
    similar,
    similar_page,
)
from graphkit_core.lens.results import VERDICTS as STORED
from graphkit_core.lens.similar import RULE, kind_of
from graphkit_core.review.kinds import (
    CLAIM,
    DOUBT,
    EVIDENCE,
    EVIDENCE_FIRST,
    FINDING,
    KINDS,
    VERDICT,
)
from graphkit_core.review.steps import INTRO, Walk

PROMPT = """You judge one function.

- `changes`: what it
  changes, **by itself**.
- `directness`: `direct` or <b>none</b>.

## Tone
Be brief.

## More about changes
1. A declaration
   is no change.

## User
{pack}
"""
SHA = hashlib.sha256(PROMPT.encode()).hexdigest()[:16]


def rec(name, uid="", prompt="p.md", sha=SHA, **answer):
    full = {"changes": ["links"], "directness": "direct", "summary": "s", "confidence": "high"}
    made = {"job": "j", "prompt": prompt, "prompt_sha": sha}
    return {"uid": uid or name, "qname": name, "answer": full | answer, "provenance": made}


@pytest.fixture
def make(tmp_path):
    def make(*records, name="run"):
        folder = tmp_path / "runs" / name
        folder.mkdir(parents=True)
        (folder / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
        return Results(folder)

    return make


def line(make, name="x", **answer):
    res = make(rec("f") | {"answer": answer}, name=name)
    return claim_line(res.records["f"])


def at(res, uid, step, **what):
    walk = Walk(at=step, kind=FINDING)
    return FindingPage(res, uid, walk, str, **what).page()


# ---- the claim ----------------------------------------------------------------------------------
def test_the_claim_in_one_line(make):
    say = {"mutates": ["links"], "directness": "direct", "conditional": "always", "summary": "s"}
    assert line(make, "a", **say) == "Claim: changes links, directly, always"
    say |= {"mutates": ["objects", "links"], "conditional": "some-paths"}
    assert line(make, "b", **say) == "Claim: changes objects and links, directly, on some paths"
    say |= {"mutates": [], "directness": "none"}
    assert line(make, "c", **say) == "Claim: changes nothing"
    say |= {"mutates_via": ["links"], "directness": "indirect"}
    assert line(make, "d", **say) == (
        "Claim: changes nothing itself, through what it calls: links, indirectly, on some paths"
    )


def test_the_claim_of_any_other_job_and_of_no_answer(make):
    assert line(make, "a", is_safe=True, why_not=[]) == "Claim: is safe: yes, why not: nothing"
    assert line(make, "b", summary="It\nadds  one.") == "Claim: It adds one."
    assert line(make, "c") == "Claim: none, the model gave no usable answer"
    long = line(make, "d", text="word " * 60)
    assert len(long) <= 110 and long.endswith("...")
    assert "‮" not in line(make, "e", text="a‮b")


def test_each_stored_verdict_has_one_button():
    assert set(FINDING.verdicts) == set(STORED)
    assert all(v.means.endswith(name) for name, v in FINDING.verdicts.items())
    assert [v.says for v in FINDING.verdicts.values()] == ["Right", "Wrong", "Partly right..."]


# ---- the rule -----------------------------------------------------------------------------------
def test_the_rule_is_taken_only_when_its_hash_matches(make, tmp_path):
    res = make(rec("f"))
    far = tmp_path / "prompts"
    far.mkdir()
    assert rule_of(res, "f", [far]).why.endswith("is not with these results (p.md).")
    (res.run_dir / "p.md").write_text(PROMPT + "changed")
    assert "with another text" in rule_of(res, "f", [far]).why
    (far / "p.md").write_text(PROMPT)
    assert rule_of(res, "f", [far]).text and not rule_of(res, "f").text
    (far / "p.md").unlink()
    (res.run_dir.parent / "p.md").write_text(PROMPT)  # beside the collection
    assert rule_of(res, "f").text


@pytest.mark.parametrize("name", ["../p.md", "/etc/passwd", "a/p.md", "..", "", "p.md\n", "a\\b"])
def test_a_rule_is_never_read_from_elsewhere(make, name):
    res = make(rec("f", prompt=name))
    (res.run_dir.parent.parent / "p.md").write_text(PROMPT)
    rule = rule_of(res, "f")
    assert not rule.text and "not with these results" in rule.why


def test_a_rule_without_a_hash_is_not_believed(make):
    res = make(rec("f", sha=""))
    (res.run_dir / "p.md").write_text(PROMPT)
    assert "not which version" in rule_of(res, "f").why


def test_the_parts_that_name_the_claims_fields(make):
    res = make(rec("f"), rec("g") | {"answer": {"other": 1}})
    (res.run_dir / "p.md").write_text(PROMPT)
    rule = rule_of(res, "f")
    assert rule.left_out == ("Tone", "User") and "## More about changes" in rule.text
    assert "Be brief" not in rule.text and rule.text.startswith("You judge")
    whole = rule_of(res, "g")
    assert whole.left_out == () and whole.text == PROMPT.strip("\n")


def test_the_rule_is_folded_and_shown_as_plain_text(make):
    res = make(rec("f"))
    (res.run_dir / "p.md").write_text(PROMPT)
    folded = rule_page(rule_of(res, "f"), False)
    assert "Show the rule" in folded and "\n" not in folded
    assert event_of("ev:rule:toggle").kind == "rule" and "(ev:rule:toggle)" in folded
    page = rule_page(rule_of(res, "f"), True)
    assert "Hide the rule" in page and r"\<b\>none\</b\>" in page and r"\*\*by itself\*\*" in page
    assert "what it changes" in page  # a line broken for its width is joined again
    assert "Left out, as they name no field of the claim: Tone, User" in page
    shown = at(res, "f", CLAIM, rule=page)
    assert shown.index("The model's answer") < shown.index("The rule")


# ---- similar claims -----------------------------------------------------------------------------
def test_the_kind_of_a_function_from_its_name(make):
    names = {
        "App::Part::Part": ("constructor", ""),
        "App::Part::~Part": ("destructor", ""),
        "App::Map<A::B, C<D>>::Map": ("constructor", ""),
        "App::Map<int>::Map<int>": ("constructor", ""),
        "App::Part::add(App::X)": ("member", "App::Part"),
        "App::Part::operator<": ("member", "App::Part"),
        "add": None,
    }
    res = make(*(rec(n) for n in names), rec("App::add", uid="c:@N@App@F@add#"))
    assert {n: kind_of(res.records[n]) for n in names} == names
    assert kind_of(res.records["c:@N@App@F@add#"]) is None  # a namespace is no class


def test_the_rule_of_similarity(make):
    res = make(
        rec("A::A"),
        rec("B::B", changes=["links", "state"], summary="other words", confidence="low"),
        rec("C::C", changes=["state"]),
        rec("D::D", directness="none"),
        rec("E::~E"),
        rec("A::f"),
        rec("A::g"),
        rec("B::f"),
        rec("F::F", more=1),
        rec("G::G") | {"answer": None},
    )
    r = res.records
    assert [n for n in r if n != "A::A" and alike(r["A::A"], r[n])] == ["B::B"]
    assert [n for n in r if n != "A::f" and alike(r["A::f"], r[n])] == ["A::g"]
    assert not alike(r["G::G"], r["G::G"])


def test_earlier_verdicts_are_listed_nearest_first_also_when_they_agree(make):
    names = [f"N::{c}::{c}" for c in "ABCDEFGH"]
    res = make(
        *(rec(n) for n in names[:-1]), rec(names[-1], changes=["links", "x"]), rec("N::A::f")
    )
    assert "None in this collection yet" in similar_page(similar(res, names[0]))
    for i, n in enumerate(names[1:-1]):
        res.review(n, "accepted", note=f"note <{i}>", at=f"2026-01-0{i + 1}T00:00:00+00:00")
    res.review(names[0], "accepted")  # its own is not one of them
    res.review("N::A::f", "rejected")  # another kind
    found = similar(res, names[0])
    assert [e.record.symbol for e in found.shown] == names[6:1:-1]
    page = similar_page(found)
    assert "**6 accepted.** The 5 nearest are listed." in page and RULE in page
    assert r"note \<5\>" in page and page.count("](ev:member:") == 5
    res.review(names[-1], "corrected", {"changes": ["x"]}, at="2026-02-01T00:00:00+00:00")
    found = similar(res, names[0])
    assert names[-1] not in [e.record.symbol for e in found.shown]  # the latest, but less alike
    assert "6 accepted, 1 corrected" in similar_page(found)
    (near, *_) = similar(res, names[-1]).shown
    assert near.differs == {"changes": ["links"]}
    assert "Its answer had changes: links" in similar_page(similar(res, names[-1]))


def test_a_link_to_a_similar_member_survives_its_uid(make):
    uid = "c:@S@B>#$/(x)#&1 %"
    res = make(rec("A::A"), rec("B::B", uid=uid))
    res.review(uid, "rejected")
    page = similar_page(similar(res, "A::A"))
    event = event_of(page.split("](")[1].split(")")[0])
    assert (event.kind, event.id) == ("member", uid)
    assert "Back to A::A</a>" in at(res, uid, CLAIM, back="A::A")
    assert "Back to" not in at(res, uid, CLAIM, back="gone")


# ---- judging again ------------------------------------------------------------------------------
def test_the_later_verdict_wins_also_within_the_same_second(make):
    res = make(rec("f"))
    assert "Judged already" not in at(res, "f", VERDICT)
    when = "2026-01-01T10:00:00+00:00"
    res.review("f", "accepted", at=when)
    res.review("f", "corrected", {"directness": "none"}, at=when)
    assert res.state("f") == "corrected" and res.fields("f")["directness"] == "none"
    res.review("f", "rejected", note="no", at=when)
    again = Results(res.run_dir)
    assert again.state("f") == "rejected" and again.fields("f")["directness"] == "direct"
    (file,) = (res.run_dir / "reviews" / "j").glob("*.jsonl")
    assert len(file.read_text().splitlines()) == 3  # the earlier ones stay
    page = at(again, "f", VERDICT)
    assert "<b>Wrong</b>" in page and "2026-01-01" in page and "judge it again" in page


# ---- the steps (D50) ----------------------------------------------------------------------------
def test_a_finding_has_the_steps_of_a_change_under_its_own_names(make):
    res = make(rec("N::f", evidence=["a.cpp:3"]) | {"file": "a.cpp", "line": 1, "end": 9})
    intro = at(res, "N::f", INTRO)
    for words in ("You judge a finding", "Is this true?", "Changes: links", "N::f", "a.cpp"):
        assert words in intro, words
    assert "<b>Claim first</b> (picked)" in intro and "Evidence → Claim → Doubt → Verdict" in intro
    assert "lines 1 to 9" in at(res, "N::f", CLAIM) and "ev:lines" not in at(res, "N::f", CLAIM)
    shown = at(res, "N::f", EVIDENCE)
    assert "Step 2 of 4: Evidence" in shown and "ev:lines:3" in shown and "ev:code:show" in shown
    assert "Changes: links" not in shown  # also when the evidence comes first
    assert "no checkout" in at(res, "N::f", EVIDENCE, no_code="there is no checkout")
    assert "speaks against" in at(res, "N::f", DOUBT, doubt="Two say no.")
    assert "You have not seen" in at(res, "N::f", VERDICT)


def test_the_order_and_the_steps_seen_are_saved_and_old_lines_still_count(make):
    res = make(rec("f"), rec("g"))
    old = res.review("f", "accepted", at="2026-01-01T00:00:00+00:00")
    walk = Walk(EVIDENCE_FIRST, kind=FINDING)
    walk.go(EVIDENCE)
    walk.go(VERDICT)
    new = res.review("g", "rejected", at="2026-01-01T00:00:01+00:00", steps=walk.record())
    assert set(new) - set(old) == {"order", "seen", "not_seen"}
    assert new["order"] == "evidence first" and new["not_seen"] == ["Claim", "Doubt"]
    again = Results(res.run_dir)
    assert (again.state("f"), again.state("g")) == ("accepted", "rejected")


def test_each_kind_is_whole():
    for kind in KINDS.values():
        for order, steps in kind.orders.items():
            assert set(steps) == set(kind.questions) == set(kind.steps) and kind.about[order]
            assert steps[-2:] == (DOUBT, VERDICT)
    assert Walk("reasons first", kind=FINDING).order == "claim first"  # another kind's
