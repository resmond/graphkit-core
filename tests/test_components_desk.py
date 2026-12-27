"""One kind (D88): every surface on the desk has a description as a card has, an op says who it
is by, and the desk's and an MWidget's layers read as values that know who set them."""

from __future__ import annotations

import pytest

from graphkit_core.components import Description
from graphkit_core.components import words as W
from graphkit_core.components.engine import Engine, Verb
from graphkit_core.components.events import Event
from graphkit_core.components.values import Value, refusal
from graphkit_core.mwidget import Layout, effective, load_spec
from graphkit_core.mwidget import set_by as who
from graphkit_core.mwidget.desk import TAKES, Desk, LayoutError
from graphkit_core.mwidget.tools import layout_tools

# the panels the app registers, as it registers them (its main window and Explorer host)
APP = (
    ("graph", "Graph", "centre", True),
    ("work-items", "Work items", "left", True),
    ("explorer", "Explorer", "left", True),
    ("lenses", "Lenses", "right", False),
    ("review", "Review", "right", False),
    ("cypher", "Cypher", "bottom", False),
    ("chat", "Chat", "bottom", False),
    ("job-builder", "Job builder", "bottom", False),
    ("console", "Console", "bottom", True),
    ("diff", "Diff", "bottom", False),
)
CONSOLE = """\
id: console
title: Console
describes:
  holds_work: true
  shows: [hidden, strip, open]
  starts: strip
  stands: [docked, floating]
  at: bottom
  size: {least: [40, 4], wished: [80, 12]}
  lets_go: when the work moves on
  takes: [show, place, size]
  tells: [opened, closed]
"""


def desk() -> Desk:
    d = Desk()
    for id, title, area, shown in APP:
        d.register(id, title, area=area, shown=shown)
    d.register(
        "editor", "Editor", [[("entry", "Entry", 3), ("params", "Parameters")]], area="bottom"
    )
    return d


def test_every_panel_of_the_desk_has_a_description():
    d = desk()
    assert set(d.specs) == {s.id for s in d.surfaces}
    for id, title, area, shown in APP:
        spec, got = d.specs[id], d.described(id)
        assert (spec.id, spec.title, spec.shape) == (id, title, "card")  # one kind
        assert got == spec.description
        assert got.shows == (W.HIDDEN, W.SMALL, W.OPEN)  # not shown, shrunk, shown
        assert got.starts == (W.OPEN if shown else W.HIDDEN) and got.at == area
        assert got.stands == (W.DOCKED, W.FLOATING) and got.takes == TAKES
        assert not got.holds_work and not got.tells  # nothing says so today
    assert d.described("console").least == (0, 4)  # the form ladder's least lines
    assert d.described("graph").least == (0, 0)


def test_a_surface_holds_its_sections_and_a_section_folds_to_its_title():
    d = desk()
    assert d.described("editor").owns == ("entry", "params") and d.described("graph").owns == ()
    section = d.described("entry")
    assert (section.role, section.shows, section.starts) == ("group", (W.STRIP, W.OPEN), W.OPEN)
    d.apply({"op": "fold", "section": "entry"})
    assert d.described("entry").starts == W.STRIP and d.level("entry") == W.STRIP
    d.apply({"op": "tear", "section": "params"})
    assert d.described("editor").owns == ("entry",) and d.described("params~").owns == ("params",)
    assert d.described("params~").stands == (W.FLOATING,)  # torn out: it has no dock
    comps = d.components()
    assert set(comps) == {s.id for s in d.surfaces} | {"entry", "params"}
    Engine(comps)  # every component it names is there, and none is held twice
    with pytest.raises(LayoutError, match="no surface or section"):
        d.described("nowhere")


def test_a_panel_is_registered_from_a_spec(tmp_path):
    f = tmp_path / "console.yaml"
    f.write_text(CONSOLE)
    spec = load_spec(f)
    d = Desk()
    s = d.register_spec(spec, float_at=("bottom-right", 0.4, 0.4))
    assert (s.area, s.shown, s.float_at) == ("bottom", True, ("bottom-right", 0.4, 0.4))
    assert d.specs["console"] is spec and d.described("console") == spec.description
    assert d.described("console").holds_work and d.described("console").least == (40, 4)
    hidden = Desk().register_spec(spec, shown=False, area="left")  # what register says wins
    assert (hidden.area, hidden.shown) == ("left", False)
    f.write_text("id: notes\ntitle: Notes\n")  # no block: described by what registering implies
    plain = Desk()
    plain.register_spec(load_spec(f), area="right")
    assert plain.described("notes").at == "right" and plain.described("notes").takes == TAKES


def test_how_much_of_a_surface_shows_in_the_one_set_of_words():
    d = desk()
    assert d.level("graph") == W.OPEN and d.level("lenses") == W.HIDDEN
    assert d.level("graph", held=True) == W.AWAY and d.level("lenses", held=True) == W.HIDDEN
    d.apply({"op": "shrink", "surface": "console"})
    assert d.level("console") == W.SMALL
    d.apply({"op": "float", "surface": "console"})
    assert d.level("console") == W.OPEN


# ---- an op says who it is by
def test_an_op_is_the_hands_unless_it_says_who_it_is_by():
    d = desk()
    assert d.set_by("lenses", W.SHOWING) == ""  # as registered
    d.apply({"op": "show", "surface": "lenses"})
    assert d.set_by("lenses", W.SHOWING) == W.HAND
    d.apply({"op": "show", "surface": "graph", "by": "script"})
    assert d.set_by("graph", W.SHOWING) == W.SCRIPT
    assert d.log[-2:] == [
        {"op": "show", "surface": "lenses"},
        {"op": "show", "surface": "graph", "by": "script"},
    ]
    with pytest.raises(LayoutError, match="by is one of rule, script, agent, hand"):
        d.apply({"op": "show", "surface": "lenses", "by": "guide"})
    d.apply(
        {"op": "split", "surface": "work-items", "after": "explorer", "share": 0.6, "by": "agent"}
    )
    assert d.set_by("work-items", W.SIZE) == d.set_by("explorer", W.SIZE) == W.AGENT
    d.apply({"op": "standard"})
    assert d.set_by("lenses", W.SHOWING) == ""  # everything as registered again


def test_who_an_op_is_by_is_not_kept_and_a_kept_layout_is_as_before():
    d = desk()
    before = d.to_json()
    d.apply({"op": "show", "surface": "graph", "by": "agent"})
    assert d.to_json() == before  # the graph was shown: nothing to keep changed, nor its format
    assert "by" not in before and "specs" not in before
    assert all("by" not in s and "spec" not in s for s in before["surfaces"])
    other = desk()
    assert other.restore(d.to_json()) and other.set_by("graph", W.SHOWING) == ""
    replayed = desk()
    replayed.replay(d.log)  # a log replays, with who each op was by
    assert replayed.set_by("graph", W.SHOWING) == W.AGENT


def test_the_tools_an_agent_uses_say_agent():
    d = desk()
    tools = {t.name: t for t in layout_tools(lambda: d, d.apply)}
    tools["layout_op"].handler(
        ops=[{"op": "attention", "surface": "chat", "level": "high", "by": "hand"}]
    )
    assert (
        d.log[-1]["by"] == W.AGENT and d.set_by("chat", W.ATTENDING) == W.AGENT
    )  # it cannot say otherwise
    scripted = {t.name: t for t in layout_tools(lambda: d, d.apply, by=lambda: W.SCRIPT)}
    scripted["layout_op"].handler(ops=[{"op": "show", "surface": "lenses"}])
    assert d.set_by("lenses", W.SHOWING) == W.SCRIPT


# ---- the layers, as values that know who set them
def test_the_desks_attention_layers_say_who_set_them():
    d = desk()
    assert who.attention(d, "chat") == Value(W.MEDIUM, W.RULE)
    d.apply({"op": "guide_focus", "surfaces": ["graph"], "active": ["chat"], "by": "script"})
    assert who.attention(d, "graph") == Value(W.HIGH, W.SCRIPT)
    assert who.attention(d, "console") == Value(W.LOW, W.SCRIPT)
    d.apply({"op": "attention", "surface": "console", "level": "high"})  # the person's choice wins
    mine = who.attention(d, "console")
    assert mine == Value(W.HIGH, W.HAND, W.ASKED_AGAIN)
    assert refusal(mine, W.AGENT) == refusal(mine, W.SCRIPT) == refusal(mine, W.RULE) == W.HAND
    d.apply({"op": "attention", "surface": "chat", "level": "low", "by": "agent"})
    agents = who.attention(d, "chat")
    assert agents == Value(W.LOW, W.AGENT)  # no longer written as the person's
    assert refusal(agents, W.HAND) == "" and refusal(agents, W.RULE) == W.AGENT
    d.apply(
        {"op": "attention", "surface": "console", "level": "auto"}
    )  # asked for the default again
    assert who.attention(d, "console") == Value(W.LOW, W.SCRIPT)
    kept = desk()
    kept.restore(d.to_json())
    assert who.attention(kept, "chat") == Value(W.LOW, W.HAND, W.ASKED_AGAIN)  # kept: the person's


def test_how_much_shows_says_who_set_it():
    d = desk()
    assert who.showing(d, "lenses") == Value(W.HIDDEN)
    d.apply({"op": "show", "surface": "lenses", "by": "agent"})
    assert who.showing(d, "lenses") == Value(W.OPEN, W.AGENT)
    d.apply({"op": "shrink", "surface": "lenses"})
    assert who.showing(d, "lenses") == Value(W.SMALL, W.HAND, W.ASKED_AGAIN)
    assert who.showing(d, "lenses", held=True).value == W.AWAY


def test_an_mwidgets_layout_layers_say_who_set_them():
    rules = Layout(order=["a", "b"], hidden=["c"], labels={"a": "Alpha"}, away={"d": "strip"})
    own = Layout(order=["b", "a"], labels={"b": "Beta"}, widths={"a": 80}, away={"d": ""})
    got = who.layout(rules, own)
    assert got["order"] == Value(("b", "a"), W.HAND, W.ASKED_AGAIN)  # the person's own layer
    assert got["hidden"] == Value(("c",))  # the shared rules: the rule's
    assert got["labels.a"] == Value("Alpha") and got["labels.b"].by == W.HAND
    assert got["widths.a"] == Value(80, W.HAND, W.ASKED_AGAIN)
    assert got["away.d"] == Value("", W.HAND, W.ASKED_AGAIN)  # brought home by the person
    now = effective(rules, own)
    assert list(got["order"].value) == now.order and list(got["hidden"].value) == now.hidden
    assert {k: got[f"labels.{k}"].value for k in now.labels} == now.labels
    assert who.layout(Layout(), Layout()) == {}  # the code's own: nothing set over it


# ---- the engine on the desk's own descriptions
def test_the_engine_arranges_panels_by_what_they_declare():
    d = Desk()
    d.register("graph", "Graph", area="centre")
    work = {
        "holds_work": True,
        "shows": ["hidden", "open"],
        "at": "bottom",
        "lets_go": "when the work moves on",
    }
    for id in ("console", "diff"):
        d.register_spec(load(id, work), shown=False)
    engine = Engine(d.components())
    answer = engine.tell(Event(W.ASKED, "console"))
    assert answer.work == "console"
    assert answer.verbs == (
        Verb(W.SHOW, "console", W.OPEN, "opens_what_is_needed"),
        Verb(W.SHOW, "diff", W.HIDDEN, "one_at_a_time"),
    )
    assert (
        engine.tell(Event(W.ARRIVED, "diff", W.AGENT)).said[0].words("Diff")
        == "Diff has something waiting: its place is in use"
    )


def load(id: str, describes: dict):
    from graphkit_core.components import read
    from graphkit_core.mwidget import Spec

    return Spec(id, id.capitalize(), describes=read(describes, Description()))


# ---- a panel is a kind, and its spec says how it is registered (D90)
LENSES = """\
id: lenses
title: Lenses
describes:
  as: panel
  holds_work: true
  shows: [hidden, strip, small, open]
  starts: hidden
  stands: [floating, docked]
  at: right
  size: {least: [46, 22]}
register:
  family: review
  float_at: [top-left, 0.4, 0.88]
  most_share: 0.4
"""


def test_a_panel_stays_open_and_takes_the_desks_ops(tmp_path):
    f = tmp_path / "lenses.yaml"
    f.write_text(LENSES)
    spec = load_spec(f)
    got = spec.description
    assert got.goes_back_after is None and got.opens_on == ()  # not a card's: it stays
    assert got.takes == TAKES and got.at == "right" and got.least == (46, 22)
    assert spec.register == {
        "family": "review",
        "float_at": ["top-left", 0.4, 0.88],
        "most_share": 0.4,
    }
    f.write_text("id: x\nregister: [a]\n")
    with pytest.raises(ValueError, match="register: a block of options"):
        load_spec(f)


def test_a_spec_says_how_its_panel_is_registered(tmp_path):
    f = tmp_path / "lenses.yaml"
    f.write_text(LENSES)
    d = Desk()
    d.register("graph", "Graph")
    s = d.register_spec(load_spec(f))
    assert (s.area, s.shown, s.placement) == ("right", False, "floating")  # the first way named
    assert (s.family, s.float_at) == ("review", ("top-left", 0.4, 0.88))  # the host's own: not here
    d.apply({"op": "show", "surface": "lenses"})
    assert d.surface("lenses").placement == "floating" and d.rect("lenses").w == pytest.approx(0.4)
    d.register("work", "Work", area="left")  # a side that comes later moves its first place
    assert d.rect("lenses").w == pytest.approx(0.32)
    d.first_places()  # until the host says the panels are all there: then it stays
    d.apply({"op": "area", "area": "left", "size": 0.4})
    assert d.rect("lenses").w == pytest.approx(0.32) and d.surface("lenses").rect is not None
    d.apply({"op": "dock", "surface": "lenses"})
    d.apply({"op": "standard"})  # as registered: floating, and not shown
    assert (d.surface("lenses").placement, d.surface("lenses").shown) == ("floating", False)
    kept = d.to_json()
    again = Desk()
    again.register("graph", "Graph")
    again.register_spec(load_spec(f), float_at=("top-right", 0.3, 0.5))  # what register says wins
    assert again.restore(kept) and again.surface("lenses").float_at == ("top-right", 0.3, 0.5)
    with pytest.raises(LayoutError, match="placement is one of docked, floating"):
        Desk().register("a", "A", placement="shrunk")


def test_a_registered_surface_is_described_as_a_panel():
    d = desk()
    d.register("notes", "Notes", area="right", placement="floating")
    assert d.described("notes").stands == (W.FLOATING, W.DOCKED)
    assert d.described("graph").stands == (W.DOCKED, W.FLOATING)
    assert d.described("graph").goes_back_after is None
