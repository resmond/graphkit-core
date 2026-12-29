"""Something that goes step by step: the line, the one cursor, what a presenter's window says."""

import pytest
from test_review import FILE
from test_talk import FakeVoice

from graphkit_core.exhibit import Checkouts
from graphkit_core.review import REASONS_FIRST, ReviewSession, Walk
from graphkit_core.review.subject import read_subject
from graphkit_core.review.track import ReviewTrack
from graphkit_core.sequence import (
    AHEAD,
    CLOCK,
    DONE,
    NOW,
    START,
    Cursor,
    Mark,
    Notes,
    Presenting,
    Strip,
    positions,
    screen_for,
)
from graphkit_core.sequence.model import lanes_of
from graphkit_core.sequence.presenting import (
    ANSWER,
    DO,
    GO_ON,
    GOES_ON,
    NOTHING_SAID,
    NOWHERE,
    WORDS,
    attention,
    go_on_says,
    read_along,
    voice_head,
)
from graphkit_core.talk import ALL, ON, SPEAKING, Aloud, Talk
from graphkit_core.talk.controls import COMING, SAID, SAYING, SILENT


def test_order_is_even_and_a_clock_needs_times():
    marks = (Mark("a", "A", at=0), Mark("b", "B", at=1), Mark("c", "C", at=4))
    assert positions(Strip("x", marks)) == (0.25, 0.5, 0.75)  # the times say nothing here
    assert positions(Strip("x", marks, axis=CLOCK)) == (0, 0.25, 1)
    for bad in ((Mark("a", "A"),), (Mark("a", "A", at=2), Mark("b", "B", at=1))):
        with pytest.raises(ValueError, match="clock"):
            positions(Strip("x", bad, axis=CLOCK))
    with pytest.raises(ValueError, match="axis"):
        positions(Strip("x", marks, axis="mood"))


def test_one_lane_needs_no_name():
    lanes = (("guide", "Guide"), ("person", "Person"))
    assert not lanes_of(Strip("x", (Mark("a", "A", lane="guide"),), lanes=lanes))
    two = (Mark("a", "A", lane="guide"), Mark("b", "B", lane="person"))
    assert lanes_of(Strip("x", two, lanes=lanes)) == list(lanes)


def test_where_one_is_in_a_line():
    marks = (Mark("a", "A", result="passed"), Mark("b", "B", result="failed"))
    assert Strip("x", marks).says == "Start, 2 steps ahead"
    assert Strip("x", marks, at="b").says == "Step 2 of 2"
    assert Strip("x", marks, ended="Finished").says == "Finished: 1 passed, 1 failed"


def test_two_windows_and_one_cursor_without_an_echo():
    c, told = Cursor(("a", "b", "c")), []

    def window(name):
        def changed(what):
            told.append((name, what, c.at))
            c.go(c.at)  # as a window that answers each change by moving to where one is

        return changed

    c.watch(window("one"))
    unwatch = c.watch(window("two"))
    assert c.go("b") and not c.go("b")
    assert told == [("one", "step", "b"), ("two", "step", "b")]
    unwatch()
    unwatch()
    c.go(START)
    assert told[2:] == [("one", "step", "")] and c.previous is None and c.next == "a"
    with pytest.raises(ValueError, match="a, b, c"):
        c.go("d")


def test_a_review_is_a_cursor_whose_order_changes():
    w, told = Walk(), []
    w.watch(told.append)
    w.go("Evidence")
    assert w.set_order(REASONS_FIRST) and not w.set_order(REASONS_FIRST)
    assert told == ["step", "order"] and w.number == 2


@pytest.fixture
def track(repo):
    base, head = repo.commit(**{"a.txt": "one\n"}), repo.commit(**{"a.txt": "one\ntwo\n"})
    subject = read_subject(FILE.format(base=base, head=head), "more")
    return ReviewTrack(ReviewSession(subject, Checkouts({"demo": repo.root})))


def test_a_review_as_a_strip(track):
    walk = track.session.walk
    strip = track.strip()
    assert strip.start == "Introduction" and not strip.can_previous and strip.number == 0
    track.next()
    track.next()
    assert [m.state for m in track.strip().marks] == [DONE, NOW, AHEAD, AHEAD, AHEAD]
    walk.set_order(REASONS_FIRST)  # what was seen stays seen, wherever it stands now
    strip = track.strip()
    assert [(m.key, m.state) for m in strip.marks[:3]] == [
        ("Reason", NOW),
        ("Evidence", AHEAD),
        ("Change", DONE),
    ]
    assert strip.about == "Reasons first" and [m.key for m in strip.marks if m.is_key] == [
        "Verdict"
    ]
    track.end()
    assert walk.at == "Verdict" and not track.strip().can_next
    track.start()
    assert walk.at == ""


def test_what_a_presenter_reads_at_each_step(track):
    walk = track.session.walk
    assert track.notes().title == "Should this change be made?"
    walk.go("Evidence")
    n = track.notes()
    assert n.title == "What supports it?"
    assert [p.head for p in n.words] == [
        "Evidence 1: a.txt, line 2",
        "Evidence 2",
        "Checks that were run",
    ]
    assert n.next_title == "Doubt" and "(1)" in n.next_words and not n.waits
    walk.go("Verdict")
    assert "main window" in track.notes().do
    assert "main window" in track.notes().waits and "Change" in track.notes().words[0].text
    told = []
    track.watch(told.append)
    track.session.judged({"verdict": "approved", "note": "Good."})
    assert told == ["verdict"] and track.strip().end == "Approved"
    assert track.notes().came == "Approved: Good." and not track.notes().waits


def test_a_move_made_here_is_the_persons(track):
    moves = []
    track.moved = lambda: moves.append(track.cursor.at)
    track.next()
    track.session.walk.go("Doubt")  # somewhere else
    assert moves == [""]


def test_the_time_and_the_last_press():
    p = Presenting()
    assert p.time(5) == "" and p.pressed(5) == ""
    p.step(0, 5)
    assert p.time(9) == ""
    p.step(1, 10)
    p.step(2, 20)
    assert p.time(75) == "1:05" and p.time(3700) == "1:01:30"
    p.restart(100)
    assert p.time(103) == "0:03"
    p.press(" Next \n", 10)
    assert [p.pressed(t) for t in (12, 47, 200)] == [
        "Next, just now",
        "Next, 30 s ago",
        "Next, 3 min ago",
    ]


def test_the_screen_it_opens_on():
    assert screen_for("A", ["A", "B"]) == "B"
    assert screen_for("A", ["A", "B", "C"], "C") == "C"
    assert screen_for("A", ["A", "B"], "A") == "B"  # the main window is there now
    assert screen_for("A", ["A"], "B") == "A"


def test_the_words_of_the_voice():
    voice = FakeVoice()
    talk = Talk(voice)
    assert talk.aloud() is None and voice_head(None) == NOTHING_SAID
    talk.callout("Shown.", "Said.", "And more.")
    a = talk.aloud()
    assert (a.state, a.text, a.rest) == ("silent", "Said.", "And more.")
    talk.callout_gone()
    talk.choose(SPEAKING, ON)
    talk.coming("Shown.", "Said.", "And more.")
    talk.callout_gone()  # of the last callout: this one is still coming
    assert talk.aloud().state == "coming"
    talk.callout("Shown.", "Said.", "And more.")
    assert talk.aloud().state == "saying"
    voice.done("")
    assert (talk.aloud().state, talk.aloud().rest) == ("said", "And more.")
    talk.set_detail(ALL)
    talk.callout("Shown.", "Said.", "And more.")
    voice.done("")
    assert (talk.aloud().text, talk.aloud().rest) == ("And more.", "")
    talk.callout_gone()
    talk.coming("Next.")
    talk.not_coming()
    assert talk.aloud() is None


def test_one_thing_at_a_time_has_the_attention():
    """The words while they are read, then what the person is to do (qt-graphkit D96)."""
    here, ask = Notes("At a"), "Does it hide a box?"
    reading, read, off = (Aloud(state, "Words.") for state in (SAYING, SAID, SILENT))
    assert attention(here, reading, True, ask) == WORDS
    assert attention(here, Aloud(COMING, "Words."), True, ask) == WORDS
    assert attention(Notes("At a", coming=True), None, True, ask) == WORDS  # no flash before it
    for aloud in (read, off, None):
        assert attention(here, aloud, True, ask) == ANSWER
        assert attention(here, aloud, True, ask, answered=True) == GO_ON
        assert attention(here, aloud, True, "Press Next to go on.") == GO_ON
    # the person begins before the voice is done: it does not call them back
    assert attention(here, reading, True, ask, typing=True, typed=True) == ANSWER
    assert attention(here, reading, True, ask, typed=True, answered=True) == GO_ON
    click = Notes("At a", do="Click View")
    assert attention(click, reading, True, "Click View.") == WORDS
    assert attention(click, read, True, "Click View.") == DO
    assert attention(click, read, True, "Click View.", typing=True, typed=True) == ANSWER
    assert attention(Notes("Finished", over=True), None, False) == NOWHERE


def test_the_button_that_goes_on_says_what_it_does_or_waits_for():
    one = (Mark("a", "A"),)
    assert go_on_says(Strip("x", one, can_next=True), Notes("")) == (GOES_ON, True)
    last = Strip("x", one, can_next=True, next_says="Finish")
    assert go_on_says(last, Notes("")) == ("Finish (space bar)", True)
    assert go_on_says(last, Notes("", do="Click View")) == ("Click View", False)
    assert go_on_says(Strip("x", one), Notes("")) == ("", False)


def test_the_words_shown_are_those_that_are_said():
    here = Notes("At a", spoken="Now look at it.")
    assert read_along(here, Aloud(SAYING, "Now look."), True) == "Now look."  # a detour's too
    assert read_along(here, None, True) == "Now look at it."  # before its callout opens
    assert read_along(here, None, False) == ""
    assert read_along(here, Aloud(SILENT, "Now look."), True) == ""  # nobody reads
    assert read_along(Notes("A review"), Aloud(SAYING, "Now look."), True) == ""
