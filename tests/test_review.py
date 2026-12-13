"""Judging a proposed change: its file, the steps in two orders, the verdicts, the pages."""

import json

import pytest

from graphkit_core.exhibit import Author, Checkouts, ExhibitError
from graphkit_core.review import (
    CHANGE,
    CHANGE_FIRST,
    DOUBT,
    EVIDENCE,
    INTRO,
    ORDERS,
    REASON,
    REASONS_FIRST,
    VERDICT,
    ReviewError,
    ReviewFolder,
    ReviewSession,
    VerdictStore,
    Walk,
)
from graphkit_core.review.frame import PROVISIONAL
from graphkit_core.review.page import ReviewPage
from graphkit_core.review.subject import read_subject
from graphkit_core.source_config import ConfigError, folder_of

FILE = """
kind = "change"
title = "Say more"
project = "demo"
base = "{base}"
head = "{head}"
summary = "One line in one file."
reason = "Because **it** matters. <b>not bold</b>"
[[evidence]]
text = "It says more now."
file = "a.txt"
side = "new"
lines = "2"
[[evidence]]
text = "Nothing to show."
[[doubt]]
text = "Is it too much?"
file = "other.txt"
lines = "1-2"
[[check]]
name = "Full build"
result = "passed"
detail = "no warnings"
"""


@pytest.fixture
def made(repo):
    base = repo.commit(**{"a.txt": "one\n"})
    head = repo.commit(**{"a.txt": "one\ntwo\n"})
    subject = read_subject(FILE.format(base=base, head=head), "more")
    return subject, repo.change(base, head)


# ---- the file --------------------------------------------------------------------------------
def test_a_proposed_change_from_its_file(made):
    s, _ = made
    assert (s.title, s.project, s.asks) == ("Say more", "demo", "Should this change be made?")
    assert str(s.evidence[0].place) == "a.txt;new=2" and s.evidence[1].place is None
    assert str(s.doubt[0].place) == "other.txt;new=1-2" and s.checks[0].passed


@pytest.mark.parametrize(
    "text, why",
    [
        ("title = ", "Invalid value"),
        ('title = "x"\nhead = "1"', "base is missing"),
        ('kind = "finding"', 'kind is "change"'),
        ('title = 3\nbase = "1"\nhead = "2"', "title is a text"),
        ('evidence = "x"', "write each one as"),
        ('[[doubt]]\ntext = "x"\nfile = "a"\nlines = "9-2"', "doubt 1: lines is"),
        ('[[doubt]]\ntext = "x"\nfile = "a"\nside = "left"', "doubt 1: side is"),
        ('[[check]]\nname = "x"', "check 1: result is missing"),
    ],
)
def test_a_file_with_a_mistake_says_which(tmp_path, text, why):
    (tmp_path / "bad.toml").write_text(text)
    (entry,) = ReviewFolder(tmp_path).entries()
    assert why in entry.problem and entry.title == "bad (cannot be read)"


def test_the_folder_is_named_in_the_sources_file(tmp_path):
    assert folder_of("x", {}, "changes") is None
    assert folder_of("x", {"changes": str(tmp_path)}, "changes") == tmp_path
    with pytest.raises(ConfigError, match="changes is a folder"):
        folder_of("x", {"changes": 3}, "changes")


# ---- the steps -------------------------------------------------------------------------------
def test_doubt_stands_just_before_the_verdict_in_both_orders():
    for steps in ORDERS.values():
        assert steps[-2:] == (DOUBT, VERDICT) and sorted(steps) == sorted(ORDERS[CHANGE_FIRST])


def test_forward_back_and_the_ends():
    w = Walk(REASONS_FIRST)
    assert (w.at, w.number, w.previous, w.next) == (INTRO, 0, None, REASON)
    went = []
    while w.next:
        w.go(w.next)
        went.append(w.at)
    assert went == [REASON, EVIDENCE, CHANGE, DOUBT, VERDICT] == w.seen and w.not_seen == []
    while w.previous:
        w.go(w.previous)
    assert w.at == REASON and w.previous == INTRO


def test_the_other_order_midway_keeps_the_step():
    w = Walk(CHANGE_FIRST)
    w.go(CHANGE)
    w.go(REASON)
    w.set_order(REASONS_FIRST)
    assert (w.at, w.number, w.next, w.seen) == (REASON, 1, EVIDENCE, [CHANGE, REASON])
    with pytest.raises(ValueError):
        w.set_order("sideways")
    assert Walk("sideways").order == CHANGE_FIRST  # remembered by another version


def test_final_never_blocks_and_names_what_was_missed(made):
    w = Walk(CHANGE_FIRST)
    w.go(CHANGE)
    w.go(VERDICT)
    assert w.not_seen == [REASON, EVIDENCE, DOUBT]
    page = ReviewPage(*made, w, str).page()
    assert "You have not seen" in page and "ev:step:Doubt" in page


# ---- verdicts --------------------------------------------------------------------------------
def test_a_verdict_is_one_line_with_the_order_and_what_was_seen(tmp_path, made):
    store = VerdictStore(tmp_path / "changes", now=lambda: "2026-01-02T10:00:00+00:00")
    w = Walk(REASONS_FIRST)
    w.go(REASON)
    w.go(VERDICT)
    store.add(*made, "approved", "", Author("Ada L."), w)
    store.add(*made, "commented", "Later.", Author("Ada L."), w, {"play_pen": True})
    path = tmp_path / "changes" / "reviews" / "more" / "2026-01-02-Ada-L.jsonl"
    first, second = map(json.loads, path.read_text().splitlines())
    subject, change = made
    assert first == {
        "subject": "more",
        "kind": "change",
        "title": "Say more",
        "project": "demo",
        "base": change.base,
        "head": change.head,
        "diff": change.fingerprint,
        "verdict": "approved",
        "note": "",
        "reviewer": "Ada L.",
        "at": "2026-01-02T10:00:00+00:00",
        "order": REASONS_FIRST,
        "seen": [REASON, VERDICT],
        "not_seen": [EVIDENCE, CHANGE, DOUBT],
    }
    assert second["play_pen"] is True
    with path.open("a") as f:
        f.write('{"verdict": "appr')  # cut off
    store.add(*made, "approved", "", Author("Ada L."), w)
    assert [r["verdict"] for r in store.of("more")] == ["approved", "commented", "approved"]


def test_what_is_refused(tmp_path, made):
    store, w = VerdictStore(tmp_path), Walk()
    for verdict, who, why in (
        ("changes-requested", Author("Ada"), "first say what"),
        ("commented", Author("Ada"), "first say what"),
        ("merged", Author("Ada"), "a verdict is one of"),
        ("approved", Author("a model", "agent"), "only a person"),
    ):
        with pytest.raises(ReviewError, match=why):
            store.add(*made, verdict, " ", who, w)
    assert store.of("more") == [] and not (tmp_path / "reviews").exists()


# ---- the pages -------------------------------------------------------------------------------
def test_each_page_says_what_it_is_about(made):
    w = Walk()
    said = {}
    for step in (INTRO, *w.steps):
        w.go(step)
        said[step] = ReviewPage(*made, w, lambda t: f"[{t}]", dark=True).page()
    assert PROVISIONAL in said[INTRO] and "Nothing is merged" in said[INTRO]
    assert "1 file changed, +1" in said[INTRO] and "Reasons first" in said[INTRO]
    assert "ev:file:0" in said[CHANGE] and "[Because **it**" in said[REASON]
    assert "ev:place:evidence-1" in said[EVIDENCE] and "Full build" in said[EVIDENCE]
    assert "cannot be shown" in said[DOUBT]  # its file is not in the change


def test_a_change_that_cannot_be_read_still_has_its_pages(made):
    w = Walk()
    for step in w.steps:
        w.go(step)
        page = ReviewPage(made[0], None, w, str, problem="no checkout").page()
        assert page
    w.go(CHANGE)
    assert "no checkout" in ReviewPage(made[0], None, w, str, problem="no checkout").page()


# ---- one change being judged -----------------------------------------------------------------
def test_what_is_marked_follows_the_steps(repo, made):
    s = ReviewSession(made[0], Checkouts({"demo": repo.root}), REASONS_FIRST)
    assert s.change is not None and not s.problem and s.walk.order == REASONS_FIRST
    for step, words in (
        (CHANGE, []),
        (REASON, []),
        (EVIDENCE, ["Evidence 1"]),
        (DOUBT, []),  # its place is in a file this change has not
        (VERDICT, ["Evidence 1"]),
    ):
        s.walk.go(step)
        assert [m.word for m in s.exhibit().marks] == words, step
    assert str(s.place("evidence-1")) == "a.txt;new=2"
    for none in ("evidence-2", "evidence-3", "evidence-0", "reason-1", "evidence", "doubt-x"):
        assert s.place(none) is None, none


def test_without_a_checkout_or_a_commit_it_says_why(repo, made):
    from dataclasses import replace

    s = ReviewSession(made[0], Checkouts({}))
    assert s.change is None and "demo" in s.problem
    with pytest.raises(ExhibitError, match="no checkout"):
        s.exhibit()
    gone = replace(made[0], base="1" * 40)
    assert ReviewSession(gone, Checkouts({"demo": repo.root})).problem
