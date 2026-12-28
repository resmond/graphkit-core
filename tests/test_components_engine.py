"""The engine that arranges components (D88): on the sketch pad's four panels and nine events it
gives the answer the pad's table gave, in every run of events; it names no component; and it
keeps the order of who may change what."""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

import pytest
import yaml

from graphkit_core.components import DescribeError, Description, read
from graphkit_core.components import words as W
from graphkit_core.components.engine import Answer, Engine, Said, Verb
from graphkit_core.components.events import Event
from graphkit_core.components.events import read as read_event
from graphkit_core.components.operations import OPERATIONS, Give, operation
from graphkit_core.components.values import PAUSED, Value

HERE = Path(__file__).parent / "fixtures" / "components"
FOCUS, WHEN, KEEP = "focus", "when", "keep"
DEPTH = 5
FOLD = yaml.safe_load((HERE / "fold.yaml").read_text())
DECLARED = yaml.safe_load((HERE / "components.yaml").read_text())


class Pad:
    """The pad's host, as far as the check needs it: the engine on what the fixture declares,
    told the pad's events by name, and answering in the pad's own words (as its table does)."""

    def __init__(self, apart: bool = False, change=None) -> None:
        raw = DECLARED
        comps, events = dict(raw["components"]), dict(raw["events"])
        if apart:
            comps.update(raw["apart"]["components"])
            events.update(raw["apart"]["events"])
        if change:
            change(comps)
        self.words = raw["words"]
        self.events = {k: read_event(v) for k, v in events.items()}
        self.engine = Engine({k: read(v) for k, v in comps.items()}, raw["start_in"])
        self.answer = Answer()

    def word(self, name: str, level: str) -> str:
        return self.words["sections" if self.engine.components.holder(name) else "panels"][level]

    def _said(self, answer: Answer) -> dict[str, str]:
        self.answer = answer
        out = {FOCUS: answer.work} if answer.work else {}
        return {**out, **{v.target: self.word(v.target, v.to) for v in answer.verbs}}

    def begin(self) -> dict[str, str]:
        return self._said(self.engine.begin())

    def tell(self, event: str) -> dict[str, str]:
        known = self.events.get(event)
        return self._said(self.engine.tell(known) if known else Answer())

    @property
    def now(self) -> dict[str, str]:
        shown = {k: self.word(k, v) for k, v in self.engine.showing().items()}
        return {FOCUS: self.engine.situation.work, **shown}

    def said(self) -> list[str]:
        return [s.words(s.target.capitalize()) for s in self.answer.said]

    def showing(self, name: str) -> Value:
        return self.engine.values.get(name, W.SHOWING)


class Table:
    """The pad's first engine: each event looked up in a table that names every panel."""

    def __init__(self, now: dict[str, str] | None = None) -> None:
        self.fold = FOLD
        self.now = dict(now or {})

    def begin(self) -> dict[str, str]:
        return self._do(self.fold["start"])

    def tell(self, event: str) -> dict[str, str]:
        want = self.fold["events"].get(event, {})
        if want.get(WHEN, self.now.get(FOCUS)) != self.now.get(FOCUS):
            return {}
        return self._do(want)

    def _do(self, want: dict[str, str]) -> dict[str, str]:
        do = {k: v for k, v in want.items() if k != WHEN and v != KEEP}
        self.now.update(do)
        return do


def differences(depth: int) -> tuple[int, list]:
    """Every run of up to ``depth`` events from the start: where the engine and the table answer
    differently (no further down a run that already differs)."""
    pad, table = Pad(), Table()
    names, out, runs = list(FOLD["events"]), [], 0
    if pad.begin() != table.begin():
        return 1, [((), pad.now, table.now)]

    def walk(run: tuple[str, ...], state, now: dict[str, str]) -> None:
        nonlocal runs
        for name in names:
            runs += 1
            pad.engine.state = state
            t = Table(now)
            a, b = pad.tell(name), t.tell(name)
            if a != b:
                out.append(((*run, name), a, b))
            elif len(run) + 1 < depth:
                walk((*run, name), pad.engine.state, t.now)

    walk((), pad.engine.state, table.now)
    return runs, out


def test_the_engine_gives_the_tables_answer_in_every_run_of_up_to_five_events():
    runs, diff = differences(DEPTH)
    assert runs == 9 + 81 + 729 + 6561 + 59049
    assert diff == []


def test_the_fixture_is_the_pads_four_panels_and_nine_events():
    pad, table = Pad(), Table()
    assert set(pad.events) == set(table.fold["events"]) and len(pad.events) == 9
    tops = [k for k in pad.engine.components if pad.engine.components.holder(k) is None]
    assert tops == ["explorer", "whiteboard", "idea", "plan"]


def test_it_answers_with_verbs_and_which_operation_gave_each():
    pad = Pad()
    assert pad.begin() == Table().begin() and pad.now[FOCUS] == "explorer"
    assert pad.now["plan"] == "bar" and "idea" not in pad.now  # it names no start: left as it is
    assert pad.tell("a mouse move") == {} and pad.tell("none.picked") == {}
    assert pad.tell("whiteboard.used") == {
        "focus": "whiteboard",
        "explorer": "narrow",
        "plan": "bar",
    }
    assert pad.answer == Answer(
        (
            Verb(W.SHOW, "explorer", W.SMALL, "gives_way"),
            Verb(W.SHOW, "plan", W.STRIP, "gives_way"),
        ),
        work="whiteboard",
    )
    assert pad.answer.why() == ["gives_way: show explorer small", "gives_way: show plan strip"]
    assert pad.engine.situation.how == W.POINTING and pad.engine.situation.work == "whiteboard"
    assert pad.engine.tell(Event(W.PRESS, "nowhere")) == Answer()


# ---- no operation names a component or an event
def test_no_operation_names_a_component_or_an_event():
    raw = DECLARED
    names = set(raw["components"]) | set(raw["events"])
    names |= set(raw["apart"]["components"]) | set(raw["apart"]["events"])
    names |= {k.partition("/")[0] for k in names} | {k.partition("/")[2] for k in names} - {""}
    assert len(names) > 30
    for op in OPERATIONS:
        source = inspect.getsource(op.work)
        named = sorted(w for w in names if re.search(rf"\b{re.escape(w)}\b", source))
        assert not named, f"{op.name} names {named}"


def test_an_operation_spells_no_word_of_its_own():
    """Every word in an operation is the vocabulary's: a text of its own would be a name."""
    for op in OPERATIONS:
        tree = ast.parse(inspect.getsource(op.work))
        fn = tree.body[0]
        own = [
            n.value
            for line in fn.body[1:]  # after what it says of itself
            for n in ast.walk(line)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value
        ]
        assert not own, f"{op.name} spells {own}"


READS = {  # what reading this of a description, of the components or of what holds now rests on
    **{w: w for w in ("holds_work", "wants_room", "shows", "at", "lets_go", "details", "owns")},
    "opens_on": "opens_on",
    "lowest": "shows", "standing_low": "shows", "closed": "shows", "nearest": "shows",
    "holder": "owns", "holders": "owns", "top": "owns",
    "window": "details", "showing": "showing", "standing": "standing",
}  # fmt: skip


def test_an_operation_reads_what_it_says_it_needs_and_gives_what_it_says():
    situation = {"work", "how", "leads", "picked"}
    for op in OPERATIONS:
        tree = ast.parse(inspect.getsource(op.work))
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        calls = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        reads = {READS[a] for a in attrs if a in READS}
        reads |= {"lets_go"} if "_release" in calls else set()
        reads |= {"at", "standing"} if "_place" in calls else set()  # where it stands now
        assert reads == set(op.needs), op.name
        assert attrs & situation == set(op.uses), op.name
        assert set(op.when) <= set(W.EVENTS) and set(op.gives) <= {*W.VERBS, W.WORK}
        assert op.says and 1 <= op.rule <= 25


def test_an_operation_that_gives_what_it_did_not_say_is_stopped():
    @operation(when=(W.PRESS,), needs=(), gives=(W.SHOW,), rule=8)
    def stands_out(e, now):
        """A component pressed stands out."""
        return [Give(W.ATTEND, e.where, W.HIGH)]

    engine = Engine({"a": Description()}, operations=(stands_out,))
    with pytest.raises(ValueError, match="stands_out gives 'attend'"):
        engine.tell(Event(W.PRESS, "a"))


# ---- the agreed order
def test_what_the_person_set_holds_until_it_is_released():
    pad = Pad(apart=True)
    pad.begin()
    assert pad.tell("plan.asked")["plan"] == "full"
    assert pad.showing("plan") == Value(W.OPEN, W.HAND, W.WORK_MOVES_ON)
    assert (
        pad.tell("agent.closes.plan") == {} and pad.now["plan"] == "full"
    )  # an agent does not undo it
    assert pad.answer.why() == ["keeps_a_way_back: show plan strip - refused, set by hand"]
    assert pad.said() == ["Plan stays as you set it"]
    assert pad.tell("script.closes.plan") == {} and pad.said() == [
        "Plan stays as you set it"
    ]  # nor a script
    assert pad.tell("whiteboard.used")["plan"] == "bar"  # the work moved on: it let go
    assert pad.showing("plan") == Value(W.STRIP, W.RULE)
    assert pad.tell("plan.asked")["plan"] == "full"
    assert pad.tell("plan.closed") == {"plan": "bar"}  # the person's own closing is let through
    assert pad.showing("plan") == Value(W.STRIP, W.HAND, W.ASKED_AGAIN)  # until asked for again
    assert (
        pad.tell("readback.new") == {"plan/readback": "open"} and pad.said() == []
    )  # an agent may change what the start set
    assert pad.tell("idea.read") == {"idea": "full"}
    assert not pad.showing("idea").held  # only a place one works in is held by asking


def test_what_follows_from_the_persons_act_is_the_rules():
    pad = Pad(apart=True)
    pad.begin()
    assert pad.tell("diff.asked") == {"focus": "diff", "diff": "full", "console": "bar"}
    assert pad.tell("console.asked") == {"focus": "console", "console": "full", "diff": "out"}
    assert pad.showing("diff") == Value(W.HIDDEN, W.RULE)  # put away as a consequence: no hold
    assert pad.tell("agent.shows.diff") == {}  # the console holds the place
    assert pad.said() == ["Diff has something waiting: its place is in use"]
    assert pad.answer.said == (Said(W.WAITING, "diff"),)
    assert pad.tell("whiteboard.used")["console"] == "bar"
    assert (
        pad.tell("agent.shows.diff") == {"diff": "full"} and pad.said() == []
    )  # the rule put it away: the agent may bring it back
    assert pad.showing("diff") == Value(W.OPEN, W.AGENT)


def test_what_follows_from_the_persons_act_may_put_away_what_an_agent_opened():
    pad = Pad(apart=True)
    pad.begin()
    assert pad.tell("agent.shows.diff") == {"diff": "full"}
    assert pad.showing("diff") == Value(W.OPEN, W.AGENT)
    said = pad.tell("console.asked")  # the person asks for another at its place
    assert said["console"] == "full" and said["diff"] == "out" and pad.said() == []
    assert pad.showing("diff") == Value(W.HIDDEN, W.RULE)  # and it carries no hold


def test_what_follows_from_an_agents_act_does_not():
    two = {
        k: Description(shows=(W.STRIP, W.OPEN), holds_work=True, at="bottom") for k in ("a", "b")
    }
    engine = Engine(two)
    engine.tell(Event(W.ASKED, "a", by=W.SCRIPT))
    answer = engine.tell(Event(W.ASKED, "b", by=W.AGENT))
    assert answer.why()[-1] == "one_at_a_time: show a strip - refused, set by script"
    assert engine.showing()["a"] == W.OPEN


def test_a_refused_change_is_said_and_not_dropped():
    pad = Pad(apart=True)
    pad.begin()
    pad.tell("plan.asked")
    answer = pad.engine.tell(pad.events["agent.closes.plan"])
    asked = Verb(W.SHOW, "plan", W.STRIP, "keeps_a_way_back")
    assert answer == Answer(said=(Said(W.REFUSED, "plan", W.HAND, asked),)) and answer
    assert answer.said[0].words("Plan") == "Plan stays as you set it"
    assert Said(W.REFUSED, "diff", W.AGENT).words() == "diff stays as the agent set it"
    assert (
        Said(W.REFUSED, "diff", PAUSED).words("Diff")
        == "Diff is left as it is: the script is paused"
    )


def test_closing_a_panel_by_its_own_button_is_not_work_in_it():
    """The slice got this wrong once: the press on a panel's x was told as work in the panel, the
    work "moved on", and what the person had asked for elsewhere let go."""
    pad = Pad(apart=True)
    pad.begin()
    pad.tell("plan.asked")
    pad.tell("agent.shows.diff")  # it waits: the plan is not at its place, so it opens
    assert pad.tell("diff.x.pressed") == {} and pad.engine.situation.work == "plan"
    assert pad.tell("diff.closed") == {"diff": "out"}
    assert pad.showing("plan").held  # the work is still in the plan
    assert pad.tell("agent.closes.plan") == {} and pad.said() == ["Plan stays as you set it"]
    assert pad.tell("diff.used")["focus"] == "diff"  # a press in what it holds is work in it
    assert not pad.showing("plan").held


def test_while_the_person_has_paused_a_script_an_agent_changes_nothing():
    pad = Pad(apart=True)
    pad.begin()
    pad.engine.tell(Event(W.PAUSED, "explorer", by=W.HAND))
    assert pad.engine.situation.leads == W.SCRIPT_PAUSED
    assert pad.tell("agent.shows.diff") == {} and pad.said() == [
        "Diff is left as it is: the script is paused"
    ]
    assert pad.tell("script.closes.plan") == {
        "plan": "bar"
    }  # it is a bar already: saying so again is let through
    pad.engine.tell(Event(W.STOPPED, "explorer", by=W.HAND))
    assert pad.tell("agent.shows.diff") == {"diff": "full"}


def test_what_releases_a_value_can_be_told_by_the_host():
    pad = Pad(apart=True)
    pad.begin()
    pad.tell("plan.closed")
    assert pad.tell("agent.shows.diff") == {"diff": "full"}
    assert pad.showing("plan").until == W.ASKED_AGAIN
    assert pad.engine.release(W.ASKED_AGAIN, "plan") == [
        ("plan", W.SHOWING)
    ]  # asked for the default
    assert pad.showing("plan") == Value(W.STRIP)


# ---- panels the table never had
def test_panels_the_table_never_had():
    pad = Pad(apart=True)
    pad.begin()
    assert pad.tell("whiteboard.used") == {
        "focus": "whiteboard",
        "explorer": "narrow",
        "plan": "bar",
        "console": "bar",
    }
    assert pad.tell("one.picked") == {"idea": "full", "properties": "full"}
    assert pad.tell("console.asked") == {"focus": "console", "console": "full", "diff": "out"}
    assert pad.tell("none.picked") == {}  # the work is in the console now
    assert pad.tell("whiteboard.used")["console"] == "bar"  # what was asked for folds away again
    assert pad.tell("diff.asked") == {"focus": "diff", "diff": "full", "console": "bar"}
    assert pad.tell("plan.asked") == {
        "focus": "plan",
        "plan": "full",
        "idea": "out",
    }  # the bottom is left alone


def test_a_changed_description_holds_from_the_next_event_and_a_broken_one_changes_nothing():
    pad = Pad()
    pad.begin()
    assert pad.tell("whiteboard.used")["explorer"] == "narrow"
    described = dict(pad.engine.components)
    plain = {**described, "whiteboard": read({"holds_work": True, "shows": ["open"]})}
    pad.engine.describe(plain)  # the whiteboard no longer wants room
    pad.tell("explorer.used")
    assert pad.tell("whiteboard.used") == {"focus": "whiteboard"}
    with pytest.raises(DescribeError, match="idea: details: there is no component"):
        pad.engine.describe({k: v for k, v in described.items() if k != "whiteboard"})
    assert set(pad.engine.components) == set(plain)


def test_a_description_that_names_what_is_not_there():
    a = Description(owns=("b",))
    with pytest.raises(DescribeError, match="a: owns: there is no component"):
        Engine({"a": a})
    with pytest.raises(DescribeError, match="held already"):
        Engine({"a": a, "b": Description(), "c": Description(owns=("b",))})
    with pytest.raises(DescribeError, match="holds itself|held already"):
        Engine({"a": a, "b": Description(owns=("a",))})
    with pytest.raises(ValueError, match="start in"):
        Engine({"a": Description()}, start_in="b")


# ---- where components stand now (D90): what is docked shares its side
def _three() -> Engine:
    work = {"holds_work": True, "shows": ("hidden", "open"), "lets_go": True}
    return Engine(
        {
            "chat": Description(at="bottom", **work),
            "console": Description(at="bottom", opens_on=(W.ON_ARRIVAL,), **work),
            "lenses": Description(at="right", **work),
            "review": Description(at="right", opens_on=(W.ON_ARRIVAL,), **work),
        }
    )


def test_what_is_docked_shares_its_side_and_what_floats_at_one_spot_does_not():
    engine = _three()
    for name in ("chat", "console"):
        engine.put(name, W.STANDING, W.DOCKED)
        engine.put(name, W.SHOWING, W.OPEN, W.HAND)
    for name in ("lenses", "review"):  # both float at the same corner of the graph
        engine.put(name, W.STANDING, W.FLOATING)
        engine.put(name, W.AT, "top-left")
    assert engine.tell(Event(W.ASKED, "chat")).verbs == (
        Verb(W.SHOW, "chat", W.OPEN, "opens_what_is_needed"),
    )  # the console stays: they share the bottom
    assert engine.tell(Event(W.ASKED, "lenses")).verbs == (
        Verb(W.SHOW, "lenses", W.OPEN, "opens_what_is_needed"),
        Verb(W.SHOW, "review", W.HIDDEN, "one_at_a_time"),
    )
    answer = engine.tell(Event(W.ASKED, "review"))  # the work moves on: Lenses lets go
    assert Verb(W.SHOW, "lenses", W.HIDDEN, "one_at_a_time") in answer.verbs and not answer.said
    engine.put("review", W.STANDING, W.DOCKED)  # the person docked it: they stand apart now
    assert engine.tell(Event(W.ASKED, "lenses")).verbs == (
        Verb(W.SHOW, "lenses", W.OPEN, "opens_what_is_needed"),
    )
    assert engine.showing()["review"] == W.OPEN


def test_what_arrives_waits_only_for_a_place_for_one():
    engine = _three()
    engine.put("chat", W.STANDING, W.DOCKED)
    engine.put("console", W.STANDING, W.DOCKED)
    engine.put("chat", W.SHOWING, W.OPEN, W.HAND)
    answer = engine.tell(Event(W.ARRIVED, "console", W.AGENT))
    assert answer.verbs == (Verb(W.SHOW, "console", W.OPEN, "opens_what_is_needed"),)
    engine.put("lenses", W.SHOWING, W.OPEN, W.HAND)  # not said how they stand: as declared
    assert engine.tell(Event(W.ARRIVED, "review", W.AGENT)).said[0].sign == W.WAITING


def test_the_host_says_what_stands_and_who_set_it():
    engine = _three()
    engine.put("chat", W.SHOWING, W.OPEN, W.HAND)
    held = engine.values.get("chat", W.SHOWING)
    assert (held.value, held.by, held.until) == (W.OPEN, W.HAND, W.ASKED_AGAIN)
    engine.put("chat", W.SHOWING, W.HIDDEN, W.AGENT)
    assert engine.values.get("chat", W.SHOWING) == Value(W.HIDDEN, W.AGENT)
    with pytest.raises(ValueError, match="term: 'colour' is not one of"):
        engine.put("chat", "colour", "red")


def test_what_arrives_where_nothing_opens_for_it_waits_and_that_is_said_until_it_is_opened():
    """The owner, 2026-12-27: a component says in what it opens on whether what arrives opens it."""
    engine = _three()  # the chat does not open on arrival; the console does
    engine.put("chat", W.SHOWING, W.HIDDEN)
    answer = engine.tell(Event(W.ARRIVED, "chat", W.AGENT))
    assert answer.verbs == () and answer.said == (Said(W.WAITING, "chat"),)
    assert answer.why() == ["chat: waiting"] and engine.showing()["chat"] == W.HIDDEN
    assert W.WAITING == "waiting" and W.WAITING in W.SIGNS  # the sign, not who leads a script
    opened = engine.tell(Event(W.OPENED, "chat"))
    assert opened.verbs == (Verb(W.CLEAR, "chat", "", "says_what_waits"),)
    engine.put("chat", W.SHOWING, W.OPEN, W.HAND)
    assert not engine.tell(Event(W.ARRIVED, "chat", W.AGENT))  # it is open: nothing waits
    for name in ("chat", "console"):
        engine.put(name, W.STANDING, W.DOCKED)  # they share the bottom
    engine.put("console", W.SHOWING, W.HIDDEN)
    shows = engine.tell(Event(W.ARRIVED, "console", W.AGENT))  # it opens on arrival: no sign
    assert [str(v) for v in shows.verbs] == ["opens_what_is_needed: show console open"]
    assert not shows.said
