"""MWidgets as data (qt-graphkit D63): specs, layouts layer over layer, moving items between
MWidgets, the person's store, publishing with authority."""

from __future__ import annotations

import pytest

from graphkit_core.mwidget import (
    Defaults,
    Item,
    Layout,
    Spec,
    SpecError,
    Store,
    allows,
    arranged,
    effective,
    load_roles,
    load_spec,
    move_item,
)

BAR = """\
id: bottom-bar
title: Bottom bar
shape: bar
place: bottom
items:
  - {key: console, label: Console, kind: action}
  - {key: talk, label: Talk, kind: part, group: window}
  - {key: fit, label: Fit all, kind: action, hidden: true}
"""


def bar(tmp_path):
    p = tmp_path / "bottom-bar.yaml"
    p.write_text(BAR)
    return load_spec(p)


def strip():
    return Spec("strip", "Strip", "bar", "top-right", (Item("filter", "Filter", "action"),))


def test_a_spec_reads_from_yaml(tmp_path):
    s = bar(tmp_path)
    assert (s.id, s.shape, s.place, s.keys) == (
        "bottom-bar",
        "bar",
        "bottom",
        ["console", "talk", "fit"],
    )
    assert s.item("fit").hidden
    assert s.direction == "row"  # unless the spec says column
    assert [i.group for i in s.items] == ["", "window", ""]


@pytest.mark.parametrize(
    "text, words",
    [
        ("id: x\nshape: round\n", "shape"),
        ("id: x\nitems: [{key: a, kind: dial}]\n", "kind"),
        ("id: x\nitems: [{key: a, kind: choice}]\n", "choices"),
        ("id: x\nitems: [{key: a, kind: action}, {key: a, kind: action}]\n", "twice"),
        ("id: x\nitems: [{key: a, kind: action, colour: red}]\n", "unknown"),
        ("id: x\nsummary: [b]\n", "summary"),
        ("id: x\nshape: bar\ndirection: diagonal\n", "direction"),
        ("id: x\nshape: menu\nitems: [{key: a, kind: part}]\n", "cannot hold"),
    ],
)
def test_a_bad_spec_says_what_is_wrong(tmp_path, text, words):
    p = tmp_path / "x.yaml"
    p.write_text(text)
    with pytest.raises(SpecError, match=words):
        load_spec(p)


def test_a_card_label_shows_its_summary_values():
    s = Spec(
        "t",
        "Tuning",
        items=(
            Item("glide", "Glide", "slider", lo=0, hi=2000, unit=" ms", default=900),
            Item("way", "Way", "choice", choices=("follow", "stay")),
        ),
        summary=("glide", "way"),
    )
    assert s.summary_text({"way": 1}) == "glide 900 ms · stay"


def test_the_code_layer_alone_keeps_the_spec_order_and_its_hidden_items(tmp_path):
    out = arranged({"bottom-bar": bar(tmp_path)}, {})["bottom-bar"]
    assert [(p.ref, p.hidden) for p in out] == [("console", False), ("talk", False), ("fit", True)]


def test_the_persons_layer_wins_over_the_rules():
    rules = Layout(order=["b", "a"], labels={"a": "A rule"}, hidden=["b"])
    own = Layout(labels={"a": "Mine"}, hidden=[])
    e = effective(rules, own)
    assert e.order == ["b", "a"] and e.labels == {"a": "Mine"} and e.hidden == []


def test_items_the_code_dropped_go_and_new_ones_come_at_the_end(tmp_path):
    lay = {"bottom-bar": Layout(order=["gone", "fit", "console"])}
    out = arranged({"bottom-bar": bar(tmp_path)}, lay)["bottom-bar"]
    assert [p.ref for p in out] == ["fit", "console", "talk"]


def test_an_item_moves_to_another_mwidget_and_back(tmp_path):
    specs = {"bottom-bar": bar(tmp_path), "strip": strip()}
    lay = {"bottom-bar": Layout(away={"fit": "strip"}, labels={"fit": "Fit"})}
    out = arranged(specs, lay)
    assert [p.ref for p in out["bottom-bar"]] == ["console", "talk"]
    moved = out["strip"][-1]
    assert (moved.ref, moved.home, moved.label) == ("bottom-bar/fit", "bottom-bar", "Fit")
    assert not moved.hidden  # shown where it was moved to, though hidden at home by the code layer
    lay["bottom-bar"] = effective(lay["bottom-bar"], Layout(away={"fit": ""}))  # back home
    assert [p.ref for p in arranged(specs, lay)["strip"]] == ["filter"]


def test_an_item_sent_nowhere_stays_home(tmp_path):
    out = arranged({"bottom-bar": bar(tmp_path)}, {"bottom-bar": Layout(away={"fit": "gone"})})
    assert [p.ref for p in out["bottom-bar"]] == ["console", "talk", "fit"]


def test_move_item_takes_over_the_order_shown():
    lay = Layout()
    move_item(lay, ["a", "b", "c"], "c", -1)
    assert lay.order == ["a", "c", "b"]
    move_item(lay, ["a", "c", "b"], "a", -5)  # stops at the end
    assert lay.order == ["a", "c", "b"]


def test_the_store_keeps_values_layout_and_only_lasting_states(tmp_path):
    s = Store(tmp_path / "own.json")
    s.set_value("t", "glide", 700)
    s.set_state("t", "expanded")
    s.state("t").layout.hidden = ["x"]
    s.save()
    again = Store(tmp_path / "own.json")
    assert again.value("t", "glide") == 700
    assert again.state("t").state == "open"  # expanded is left as open
    assert again.state("t").layout.hidden == ["x"]
    with pytest.raises(ValueError):
        s.set_state("t", "floating")


def test_a_damaged_store_starts_over(tmp_path):
    p = tmp_path / "own.json"
    p.write_text("{not json")
    assert Store(p).states == {}


def test_publishing_needs_the_authority_and_moves_the_layout_into_the_rules(tmp_path):
    store, rules = Store(tmp_path / "own.json"), Defaults(tmp_path / "rules.json")
    store.state("b").layout = Layout(order=["y", "x"], labels={"x": "Ex"})
    with pytest.raises(PermissionError, match="no, because"):
        rules.publish("b", store, lambda: (False, "no, because"))
    assert store.state("b").layout.order == ["y", "x"]  # nothing changed
    rules.publish("b", store, lambda: (True, "yes"))
    assert store.state("b").layout.is_empty()
    assert Defaults(tmp_path / "rules.json").layout("b").order == ["y", "x"]
    assert rules.shown("b", store).labels == {"x": "Ex"}


def test_roles_from_a_file(tmp_path):
    p = tmp_path / "roles.toml"
    assert allows(load_roles(p))[0] is False  # no file: no authority
    p.write_text('person = "Pat"\nauthorities = ["publisher"]\n')
    ok, why = allows(load_roles(p))
    assert ok and "Pat holds publisher" in why
    p.write_text("not = [toml")
    assert load_roles(p).authorities == ()


def test_a_menu_bar_holds_commands_and_menus_and_a_part_sent_there_stays_home():
    menu = Spec("menu-bar", "Menu bar", "menu", "top", (Item("view", "View", "action"),))
    strip_ = Spec("strip", "Strip", "bar", "top-right", (Item("lenses", "Lenses", "part"),))
    bottom = Spec("bottom", "Bottom", "bar", "bottom", (Item("fit", "Fit all", "action"),))
    specs = {"menu-bar": menu, "strip": strip_, "bottom": bottom}
    lays = {
        "strip": Layout(away={"lenses": "menu-bar"}),
        "bottom": Layout(away={"fit": "menu-bar"}),
    }
    out = arranged(specs, lays)
    assert [p.ref for p in out["menu-bar"]] == ["view", "bottom/fit"]
    assert [p.ref for p in out["strip"]] == ["lenses"]


def test_a_cards_state_follows_its_presence():
    from graphkit_core.mwidget import card_state, kept_state, pinned_by
    from graphkit_core.mwidget.kinds import described, traits
    from graphkit_core.presence import Presence

    p = Presence(traits(described("card")))
    assert card_state(p) is None  # hidden: no state of the card
    p.show(True)
    assert card_state(p) == "label"
    p.look(True, (), now=0.0)  # the pointer comes near: it opens by itself
    assert card_state(p) == "peek"
    p.look(False, (), now=1.0)
    p.look(False, (), now=3.0)  # and goes back to its label by itself
    assert card_state(p) == "label"
    p.pin(True, now=4.0)
    assert card_state(p) == "open" and kept_state(p) == "open"
    assert card_state(p, editing=True) == "expanded"
    p.pin(False, now=5.0)
    assert kept_state(p) == "label"
    assert pinned_by("open") and pinned_by("expanded") and not pinned_by("label")


def test_a_choice_with_nothing_chosen_shows_its_first():
    assert Item("shape", "Shape", "choice", choices=("box", "round")).shown_value(None) == "box"


def test_an_item_says_what_pressing_it_does(tmp_path):
    """Safe to press is declared (the owner, 2026-12-27; D90): in the tools' words."""
    from graphkit_core.mwidget import SpecError, load_spec
    from graphkit_core.mwidget.spec import EFFECTS, VIEW
    from graphkit_core.tools import EFFECTS as OF_TOOLS

    assert EFFECTS == OF_TOOLS and VIEW in EFFECTS  # one set of words, spelt in two places

    path = tmp_path / "lenses.yaml"
    path.write_text(
        "id: lenses\nitems:\n"
        "  - {key: show, label: Show in view, kind: action, effect: view}\n"
        "  - {key: new, label: New lens, kind: action, effect: write}\n"
        "  - {key: detail, label: The page, kind: part}\n"
    )
    spec = load_spec(path)
    assert [i.effect for i in spec.items] == ["view", "write", ""]
    assert [i.others_may_press for i in spec.items] == [True, False, False]  # not said: no
    path.write_text("id: x\nitems:\n  - {key: a, kind: action, effect: harmless}\n")
    with pytest.raises(SpecError, match="item 'a': effect 'harmless' is not one of"):
        load_spec(path)
