"""Values that know who set them (D88): the order when a change meets one, and what lets go
of what the person set. Also the situation and the shape of an event."""

from __future__ import annotations

import pytest

from graphkit_core.components import Description
from graphkit_core.components import words as W
from graphkit_core.components.events import Event, read
from graphkit_core.components.situation import Situation
from graphkit_core.components.values import PAUSED, Value, Values, left_by, refusal


def test_a_value_set_by_hand_says_what_releases_it():
    assert Value(W.OPEN).by == W.RULE and not Value(W.OPEN).held
    assert Value(W.OPEN, W.HAND, W.LET_GO).held
    with pytest.raises(ValueError, match="says what releases it"):
        Value(W.OPEN, W.HAND)
    with pytest.raises(ValueError, match="only a value set by hand"):
        Value(W.OPEN, W.AGENT, W.LET_GO)
    with pytest.raises(ValueError, match="set by"):
        Value(W.OPEN, "guide")


def test_what_an_act_leaves():
    assert left_by(W.OPEN, W.HAND, W.ASKED_AGAIN) == Value(W.OPEN, W.HAND, W.ASKED_AGAIN)
    assert left_by(W.OPEN, W.HAND) == Value(W.OPEN, W.RULE)  # no hold: as what follows from an act
    assert left_by(W.OPEN, W.AGENT, W.ASKED_AGAIN) == Value(W.OPEN, W.AGENT)  # only the hand holds
    assert left_by(W.OPEN, W.SCRIPT) == Value(W.OPEN, W.SCRIPT)


@pytest.mark.parametrize("until", W.UNTIL)
def test_nobody_else_changes_what_the_person_set_until_it_is_released(until):
    held = Value(W.OPEN, W.HAND, until)
    assert [refusal(held, who) for who in W.SET_BY] == [W.HAND, W.HAND, W.HAND, ""]
    values = Values()
    values.put("plan", W.SHOWING, held)
    others = [u for u in W.UNTIL if u != until]
    assert all(values.release(u) == [] for u in others) and values.get("plan", W.SHOWING) == held
    assert values.release(until) == [("plan", W.SHOWING)]
    free = values.get("plan", W.SHOWING)
    assert free == Value(W.OPEN) and [refusal(free, who) for who in W.SET_BY] == ["", "", "", ""]


def test_a_script_ranks_as_an_agent_does():
    assert refusal(None, W.RULE) == "" and refusal(Value(W.OPEN), W.RULE) == ""
    for one, other in ((W.SCRIPT, W.AGENT), (W.AGENT, W.SCRIPT)):
        assert refusal(Value(W.OPEN, W.RULE), one) == ""  # either changes what a rule set
        assert refusal(Value(W.OPEN, other), one) == ""  # and what the other set
        assert refusal(Value(W.OPEN, one), W.RULE) == one  # which a rule then leaves alone
        assert (
            refusal(Value(W.OPEN, W.HAND, W.LET_GO), one) == W.HAND
        )  # neither what the person set
    assert refusal(Value(W.OPEN, W.AGENT), W.HAND) == ""


def test_what_follows_from_the_persons_act_meets_only_what_the_person_set():
    for one in (W.SCRIPT, W.AGENT):
        assert refusal(Value(W.OPEN, one), W.RULE, follows=W.HAND) == ""
        assert refusal(Value(W.OPEN, one), W.RULE, follows=W.AGENT) == one
        assert refusal(Value(W.OPEN, one), W.RULE, follows=W.RULE) == one
    held = Value(W.OPEN, W.HAND, W.ASKED_AGAIN)
    assert refusal(held, W.RULE, follows=W.HAND) == W.HAND
    assert refusal(held, W.AGENT, follows=W.HAND) == W.HAND


def test_while_a_script_is_paused_an_agent_changes_nothing():
    assert refusal(Value(W.OPEN), W.AGENT, W.SCRIPT_PAUSED) == PAUSED
    assert refusal(None, W.AGENT, W.SCRIPT_PAUSED) == PAUSED
    assert refusal(Value(W.OPEN), W.AGENT, W.PLAYING) == ""
    assert refusal(Value(W.OPEN), W.HAND, W.SCRIPT_PAUSED) == ""
    assert refusal(Value(W.OPEN), W.RULE, W.SCRIPT_PAUSED) == ""


def test_values_let_go_of_one_component_one_term_or_all_but_some():
    values = Values()
    for name in ("plan", "console"):
        values.put(name, W.SHOWING, Value(W.OPEN, W.HAND, W.WORK_MOVES_ON))
    values.put("plan", W.AT, Value("left", W.HAND, W.ASKED_AGAIN))
    values.put("idea", W.SHOWING, Value(W.OPEN, W.AGENT))
    assert values.release(W.WORK_MOVES_ON, but=lambda c: c == "plan") == [("console", W.SHOWING)]
    assert values.release(W.ASKED_AGAIN, "plan", W.SHOWING) == []
    assert values.release(W.ASKED_AGAIN, "plan") == [("plan", W.AT)]
    assert values.of(W.SHOWING) == {
        "plan": Value(W.OPEN, W.HAND, W.WORK_MOVES_ON),
        "console": Value(W.OPEN),
        "idea": Value(W.OPEN, W.AGENT),
    }
    other = values.copy()
    assert other == values and hash(other) == hash(values)
    other.put("idea", W.SHOWING, Value(W.HIDDEN))
    assert other != values and values.get("idea", W.SHOWING).by == W.AGENT


# ---- events
def test_an_event_says_what_happened_where_by_whom_and_through_what():
    e = Event(W.PRESS, "plan", W.HAND, "pointer")
    assert (e.what, e.where, e.by, e.through, e.in_content) == (
        "press",
        "plan",
        "hand",
        "pointer",
        True,
    )
    assert read({"what": "asked", "in": "plan", "by": "agent"}) == Event(W.ASKED, "plan", W.AGENT)
    assert read({"what": "picked", "in": "graph", "count": "several"}).count == W.SEVERAL
    assert not Event(W.ASKED, "plan").in_content and not Event(W.CLOSED, "plan").in_content
    for bad in (
        {"what": "clicked", "in": "plan"},
        {"what": "press", "in": "plan", "by": "guide"},
        {"what": "press", "in": "plan", "through": "touch"},
        {"what": "picked", "in": "plan"},
        {"what": "press", "in": "plan", "count": "one"},
        {"what": "press"},
        {"what": "press", "in": "plan", "to": "open"},
    ):
        with pytest.raises(ValueError):
            read(bad)


def test_a_press_on_a_components_own_controls_is_told_as_that():
    e = read({"what": "press", "in": "diff", "control": "close"})
    assert e.control == "close" and not e.in_content
    with pytest.raises(ValueError, match="control"):
        Event(W.PRESS, "diff", control="title")
    with pytest.raises(ValueError, match="only an act is on a control"):
        Event(W.CLOSED, "diff", control="close")


# ---- the situation
def test_the_situation_takes_in_what_happens():
    s = Situation(work="graph")
    assert (s.how, s.leads) == (W.IDLE, W.PERSON)
    s = s.after(Event(W.KEY, "graph"))
    assert s.how == W.TYPING and s.work == "graph"
    assert (
        s.after(Event(W.KEY, "graph", W.AGENT)).how == W.TYPING
    )  # an agent's key says nothing of the person
    assert (
        s.after(Event(W.PRESS, "graph", control="close")).how == W.TYPING
    )  # nor a press on a control
    s = s.after(Event(W.DRAG, "graph")).after(Event(W.DROP, "graph"))
    assert s.how == W.IDLE
    s = s.after(Event(W.PICKED, "graph", count=W.ONE))
    assert s.how == W.PICKING and s.picked == {"graph": W.ONE}
    for what, leads in (
        (W.STARTED, W.PLAYING),
        (W.PAUSED, W.SCRIPT_PAUSED),
        (W.STEP_REACHED, W.PLAYING),
        (W.STOPPED, W.PERSON),
    ):
        s = s.after(Event(what, "graph", W.SCRIPT))
        assert s.leads == leads
    with pytest.raises(ValueError, match="how"):
        Situation(how="thinking")


def test_the_focus_window_is_where_the_person_works_and_what_says_more_about_it():
    comps = {
        "graph": Description(holds_work=True),
        "properties": Description(details=("graph",)),
        "idea": Description(details=("graph",)),
        "plan": Description(holds_work=True),
    }
    assert Situation(work="graph").window(comps) == {"graph", "properties", "idea"}
    assert Situation(work="plan").window(comps) == {"plan"}
    assert Situation(work="plan").window(comps, of="graph") == {"graph", "properties", "idea"}
    assert Situation().window(comps) == frozenset()
