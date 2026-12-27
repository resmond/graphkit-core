"""One door for what is asked of a component: who may change what, and what is said."""

import pytest

from graphkit_core.components import words as W
from graphkit_core.components.door import Ask, Door, line, told
from graphkit_core.mwidget import Desk, Layout, LayoutError, Refused, asks
from graphkit_core.mwidget.kinds import described
from graphkit_core.mwidget.layout import arranged
from graphkit_core.mwidget.spec import Item, Spec
from graphkit_core.mwidget.state import Defaults, Store
from graphkit_core.mwidget.tools import layout_tools
from graphkit_core.presence import Presence


def test_what_the_person_asked_for_is_not_changed_by_others_and_that_is_said():
    door = Door()
    assert door.ask(Ask(W.SHOW, "talk", W.OPEN, W.AGENT), W.STRIP) is None
    assert door.set_by("talk", W.SHOW) == W.AGENT
    assert door.ask(Ask(W.SHOW, "talk", W.STRIP, W.SCRIPT), W.OPEN) is None  # they rank alike
    assert door.ask(Ask(W.SHOW, "talk", W.OPEN), W.STRIP) is None
    for by in (W.AGENT, W.SCRIPT, W.RULE):
        said = door.ask(Ask(W.SHOW, "talk", W.STRIP, by), W.OPEN)
        assert (said.sign, said.why, said.asked.to) == (W.REFUSED, W.HAND, W.STRIP)
        assert door.ask(Ask(W.SHOW, "talk", W.OPEN, by), W.OPEN) is None  # it is so already
        assert door.set_by("talk", W.SHOW) == W.HAND  # and stays the person's
    assert line(said, W.AGENT, "Talk") == (
        "An assistant asked to change Talk. It stays as you set it."
    )
    assert "the person set it" in told(said, "Talk")
    assert door.ask(Ask(W.ZOOM_TO, "talk", 2.0, W.AGENT), 1.0) is None  # another term is free
    door.release("talk", W.SHOW, W.LET_GO)
    assert door.set_by("talk", W.SHOW) == W.HAND  # it was held for something else
    door.release("talk", W.SHOW, W.ASKED_AGAIN)
    assert door.ask(Ask(W.SHOW, "talk", W.STRIP, W.AGENT), W.OPEN) is None
    with pytest.raises(ValueError, match="sets nothing"):
        Ask(W.RAISE, "talk")
    with pytest.raises(ValueError, match="by is one of"):
        Ask(W.SHOW, "talk", by="guide")


def desk() -> Desk:
    d = Desk()
    for id, area in (("explorer", "left"), ("lenses", "right"), ("chat", "right")):
        d.register(id, id.title(), area=area)
    return d


def test_the_desk_refuses_what_would_change_the_persons_own():
    d = desk()
    d.apply({"op": "hide", "surface": "lenses", "by": "agent"})
    d.apply({"op": "show", "surface": "lenses", "by": "agent"})
    d.apply({"op": "hide", "surface": "lenses"})
    with pytest.raises(Refused, match="Lenses stays as the person set it") as no:
        d.apply({"op": "show", "surface": "lenses", "by": "agent"})
    assert not d.surface("lenses").shown and d.log[-1] == {"op": "hide", "surface": "lenses"}
    assert (no.value.by, no.value.title) == (W.AGENT, "Lenses")
    d.apply({"op": "hide", "surface": "lenses", "by": "agent"})  # it is so already
    assert d.set_by("lenses", W.SHOWING) == W.HAND
    d.apply({"op": "show", "surface": "chat", "by": "agent"})  # another panel is free
    d.apply(no.value.allowed)  # the person allows it: their own act
    assert d.surface("lenses").shown and d.set_by("lenses", W.SHOWING) == W.HAND
    with pytest.raises(LayoutError, match="no surface|unknown|nowhere"):
        d.apply({"op": "hide", "surface": "nowhere", "by": "agent"})


def test_everything_back_as_registered_is_also_a_change_to_the_persons_own():
    d = desk()
    d.apply({"op": "standard", "by": "agent"})
    d.apply({"op": "area", "area": "left", "size": 0.4})
    with pytest.raises(Refused, match="the left side"):
        d.apply({"op": "standard", "by": "agent"})
    d.apply({"op": "standard"})
    d.apply({"op": "area", "area": "left", "size": 0.3, "by": "agent"})


def test_the_persons_attention_holds_until_the_default_is_asked_for():
    d = desk()
    d.apply({"op": "attention", "surface": "chat", "level": "low"})
    kept = desk()
    assert kept.restore(d.to_json())
    for one in (d, kept):  # kept from an earlier run it is the person's too
        with pytest.raises(Refused):
            one.apply({"op": "attention", "surface": "chat", "level": "high", "by": "agent"})
        one.apply({"op": "attention", "surface": "chat", "level": "auto"})
        one.apply({"op": "attention", "surface": "chat", "level": "high", "by": "agent"})


def test_a_kept_layout_does_not_say_who_set_it():
    d = desk()
    d.apply({"op": "hide", "surface": "chat"})
    assert d.restore(d.to_json()) and d.set_by("chat", W.SHOWING) == ""
    d.apply({"op": "show", "surface": "chat", "by": "agent"})


def test_the_tool_goes_on_after_a_refused_op_and_lists_it():
    d = desk()
    d.apply({"op": "hide", "surface": "lenses"})
    tool = {t.name: t for t in layout_tools(lambda: d, d.apply)}["layout_op"]
    ops = [{"op": "show", "surface": "lenses"}, {"op": "shrink", "surface": "chat"}]
    out = tool.handler(ops=ops)
    assert out["done"] == 1 and d.surface("chat").placement == "shrunk"
    assert out["refused"][0]["op"] == ops[0] and "person" in out["refused"][0]["why"]


# ---- cards
def test_what_a_card_is_asked_is_read_by_what_it_takes():
    unfolds, talk = described("unfolding card"), described("talk card")
    ask, moment = asks.read_ask("view", unfolds, {"op": "show", "to": "full", "by": "agent"})
    assert (ask.to, ask.by, moment) == (W.FULL, W.AGENT, False)
    assert asks.read_ask("view", unfolds, {"op": "show", "for_a_moment": True})[1]
    assert asks.read_ask("view", unfolds, {"op": "zoom", "to": 9})[0].to == 2.25
    assert asks.read_ask("view", unfolds, {"op": "place", "to": "top-left"})[0].by == W.HAND
    for d, op, why in (
        (talk, {"op": "place", "to": "top-left"}, "does not take 'place'"),
        (unfolds, {"op": "place", "to": "middle"}, "to is one of"),
        (unfolds, {"op": "show", "to": "wide"}, "to is one of"),
        (unfolds, {"op": "zoom", "to": True}, "a number"),
        (unfolds, {"op": "zoom", "to": float("nan")}, "a number"),
        (unfolds, {"op": "show", "corner": "x"}, "does not take corner"),
        (unfolds, {"op": "show", "by": "guide"}, "by is one of"),
    ):
        with pytest.raises(LayoutError, match=why):
            asks.read_ask("card", d, op)


def test_a_card_comes_to_a_level_it_and_its_body_have():
    card, unfolds = described("card"), described("unfolding card")
    assert asks.reach(card, W.FULL) == W.OPEN  # full is its editor, which nobody opens for it
    assert asks.reach(card, W.SMALL) == W.STRIP or asks.reach(card, W.SMALL) == W.OPEN
    assert asks.reach(unfolds, W.SMALL, (2, 3)) == W.OPEN  # no lower one than open
    assert asks.reach(unfolds, W.SMALL, (1, 3)) == W.SMALL
    assert asks.reach(unfolds, W.FULL, (2, 2)) == W.OPEN
    assert asks.reach(unfolds, W.STRIP, (2, 3)) == W.STRIP
    assert [asks.number(x) for x in (W.STRIP, W.SMALL, W.OPEN, W.FULL)] == [0, 1, 2, 3]


def test_a_card_asked_open_stays_only_when_it_is_kept():
    p = Presence(asks_traits())
    p.shown = True
    p.ask(True, True)
    p.look(False, [], 0.0)
    p.look(False, [], 99.0)
    assert p.open and p.pinned
    p.ask(False, None)
    assert p.open  # its pin holds it: a click on the label does not rest it
    p.ask(False, False)
    assert not p.open
    p.ask(True)
    p.look(False, [], 100.0)
    p.look(False, [], 109.0)
    assert not p.open


def asks_traits():
    from graphkit_core.mwidget.kinds import traits

    return traits(described("asked card"))


# ---- the items of a bar
def bar() -> dict[str, Spec]:
    items = tuple(Item(k, k.title(), "action") for k in ("a", "b", "c"))
    return {"bar": Spec("bar", "Bar", shape="bar", items=items)}


def test_an_agents_change_to_a_bar_stands_under_the_persons_own(tmp_path):
    specs, rules, store = bar(), Defaults(tmp_path / "r.json"), Store(tmp_path / "s.json")
    asked = Layout()

    def placed():
        return arranged(specs, {"bar": rules.shown("bar", store, asked)})["bar"]

    def ask(**op):
        op = asks.read_item("bar", op, placed())
        said = asks.item_refusal("bar", store.state("bar").layout, op)
        if said is None:
            hand = asks.who(op) == W.HAND
            asks.change(store.state("bar").layout if hand else asked, op, placed())
        return said

    assert ask(op="move", item="c", places=-2, by="agent") is None
    assert ask(op="rename", item="a", label="First", by="agent") is None
    assert [p.label for p in placed()] == ["C", "First", "B"]
    assert store.state("bar").layout.is_empty()  # nothing of it is kept as the person's
    assert ask(op="move", item="b", places=-2) is None
    assert [p.ref for p in placed()] == ["b", "c", "a"]
    assert ask(op="move", item="a", places=-2, by="script").why == W.HAND
    assert ask(op="hide", item="a", by="agent") is None and placed()[2].hidden
    assert ask(op="unhide", item="a") is None and not placed()[2].hidden
    assert ask(op="hide", item="c", by="agent").why == W.HAND
    for op, why in (
        ({"op": "move", "item": "z", "places": 1}, "no item"),
        ({"op": "move", "item": "a", "places": 0.5}, "whole number"),
        ({"op": "rename", "item": "a"}, "is a text"),
        ({"op": "show"}, "does not take 'show'"),
        ({"op": "hide", "item": "a", "to": "x"}, "does not take to"),
    ):
        with pytest.raises(LayoutError, match=why):
            asks.read_item("bar", op, placed())
