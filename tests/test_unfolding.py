"""Unfolding cards and the reshaped Tuning (D68): the unfolding draft's test_ladder.py, rewritten
against the MWidget items, the authoring preferences and the one timing model (focus_change);
and its graph moves (graphslice) against authoring.moves."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from graphkit_core.authoring import Query, Terrain, build
from graphkit_core.authoring import focus_change as F
from graphkit_core.authoring.moves import Trail, move, neighbours, next_stop, try_move
from graphkit_core.authoring.preferences import OPTIONS, TUNING, Preferences, specs
from graphkit_core.mwidget import Item, SpecError, Store, load_spec
from graphkit_core.mwidget import unfolding as U
from graphkit_core.schema import Schema

TUNING_SPEC = specs()[TUNING]
FIXTURE = Path(__file__).parent / "fixtures" / "authoring-schema.json"


def choices(spec=TUNING_SPEC):
    return [i for i in spec.items if i.kind == "choice"]


# ---- the ladder's rules (test_ladder.py) ------------------------------------------------------


def test_default_first():
    for spec in specs().values():
        for i in choices(spec):
            order = U.ordered(i)
            assert order[0] == U.default_index(i)
            assert sorted(order) == list(range(len(i.choices)))
    late = Item("x", "X", "choice", choices=("a", "b", "c"), default=2)
    assert U.ordered(late) == (2, 0, 1)


def test_few_choices_are_radios():
    assert U.widget_for(TUNING_SPEC.item("revelations")) == "ends"
    assert U.widget_for(TUNING_SPEC.item("glide")) == "radios"
    assert U.widget_for(TUNING_SPEC.item("pace")) == "pace"
    assert U.widget_for(Item("t", "T", "toggle")) == "checkbox"
    assert U.widget_for(Item("s", "S", "choice", choices=U.SEGMENTS)) == "segments"
    many = Item("m", "M", "choice", choices=tuple("abcde"))
    assert U.widget_for(many) == "dropdown"


def test_pull_shrinks_into_corner_and_halts():
    assert U.pull("bottom-right", 40, 40, 1.5).zoom < 1.5
    assert U.pull("bottom-right", 900, 900, 1.5).zoom == U.ZOOM_MIN
    assert not U.pull("bottom-right", 900, 900, 1.5).torn


def test_pull_away_grows_then_tears():
    up = U.pull("bottom-right", 0, -60, 1.5)
    left = U.pull("bottom-right", -60, 0, 1.5)
    assert up.zoom == left.zoom > 1.5 and not up.torn
    edge = (U.ZOOM_MAX - 1.5) * U.PX_PER_ZOOM
    assert U.pull("bottom-right", 0, -(edge + 10), 1.5).zoom == U.ZOOM_MAX
    assert U.pull("bottom-right", 0, -(edge + U.TEAR + 1), 1.5).torn
    assert not U.pull("bottom-right", 0, -(edge + U.TEAR + 1), 1.5, can_tear=False).torn
    assert U.pull("top-left", 0, 60, 1.5).zoom > 1.5  # away from the top left is down or right


def test_landing():
    assert U.landing(100, 80, 1600, 900) == "top-left"
    assert U.landing(1500, 820, 1600, 900) == "bottom-right"
    assert U.landing(800, 450, 1600, 900) is None
    assert U.landing(800, 450, 1600, 900, over_bar=True) == U.HOME
    assert U.landing(100, 820, 1600, 900) is None  # the draft's three corners by default
    assert U.landing(100, 820, 1600, 900, corners=U.CORNERS) == "bottom-left"


def test_nudge():
    assert (U.nudge(600, True), U.nudge(600, False), U.nudge(0, True)) == (720, 480, 5)
    assert U.nudge(1990, True) == 2000 and U.nudge(5, False) == 0


def test_details_match_choices():
    for spec in specs().values():
        for i in spec.items:
            assert not i.details or len(i.details) == len(i.choices), i.key
    with pytest.raises(SpecError, match="details"):
        Item("x", "X", "choice", choices=("a", "b"), details=("only one",))


def test_look_needs_sliding_nodes():
    look = TUNING_SPEC.item("look")
    vals = {"nodes": "jump"}

    def name_of(key, vals=vals):
        return vals.get(key) or U.chosen(TUNING_SPEC.item(key), None)

    assert not U.applies(look, name_of)
    assert U.applies(look, lambda k: U.chosen(TUNING_SPEC.item(k), None))


def test_switch_cursor_and_level():
    o = TUNING_SPEC.item("revelations")
    assert U.widget_for(o) == "ends"
    text, side = U.explain_other(o, 0)  # enabled: the line is for "disabled"
    assert side == 1 and "at once" in text
    off = {"revelations": "disabled"}

    def get(k):
        return off.get(k) or U.chosen(TUNING_SPEC.item(k), None)

    assert not U.applies(TUNING_SPEC.item("nodes"), get)
    assert not U.applies(TUNING_SPEC.item("pace"), get)
    assert not Preferences.read(
        lambda m, k: 1 if (m, k) == (TUNING, "revelations") else None
    ).revelations
    rows = ["revelations", "pointing", "nodes"]
    assert U.move_cursor(rows, "pointing", 1) == "nodes"
    assert U.move_cursor(rows, "revelations", -1) == "revelations"
    assert U.compact(o, 0) == "Revelations: enabled"
    assert U.compact(TUNING_SPEC.item("pace"), None) == "Revelation Pace: 600 ms"
    assert U.top_level(TUNING_SPEC) == 3 and U.top_level(specs()[OPTIONS]) == 2
    assert {i.key for i in U.shown_at(TUNING_SPEC.items, 2)} >= {"revelations", "pace"}
    assert "share:travel" not in {i.key for i in U.shown_at(TUNING_SPEC.items, 2)}


def test_the_new_fields_read_from_yaml(tmp_path):
    p = tmp_path / "card.yaml"
    p.write_text(
        "id: c\ntitle: C\nshape: card\nplace: top-left\nitems:\n"
        "  - {key: r, kind: choice, choices: [enabled, disabled], look: ends, section: S,\n"
        "     labels: [Active, Still], details: [one, two], level: 3, only_when: {x: y}}\n"
    )
    item = load_spec(p).item("r")
    assert (item.look, item.section, item.level, item.only_when) == ("ends", "S", 3, (("x", "y"),))
    assert item.labels == ("Active", "Still") and item.details == ("one", "two")


def test_a_cards_own_presentation_is_kept(tmp_path):
    store = Store(tmp_path / "m.json")
    u = U.Unfolded.read(store, TUNING)
    assert (u.zoom, u.corner, u.level) == (1.5, "", 2)  # greedy by default
    U.Unfolded(2.0, "top-right", 3).keep(store, TUNING)
    again = U.Unfolded.read(Store(tmp_path / "m.json"), TUNING)
    assert (again.zoom, again.corner, again.level) == (2.0, "top-right", 3)
    store.set_value(TUNING, U.ZOOM_KEY, 9)
    assert U.Unfolded.read(store, TUNING).zoom == U.ZOOM_MAX
    gone = U.send_to(store, OPTIONS, "top-right", {TUNING: "top-right"}, "bottom-right")
    assert gone == TUNING  # one card per corner
    assert U.Unfolded.read(store, OPTIONS).corner == "top-right"


TALK_YAML = (
    "id: talk-panel\ntitle: Talk panel\nshape: card\nplace: bottom-right\ntears: false\n"
    "items:\n"
    "  - {key: speaking, kind: part, look: line}\n"
    "  - {key: voice, kind: part, level: 3}\n"
    "  - {key: listening, kind: part, look: line}\n"
    "  - {key: trigger, kind: part, level: 3}\n"
    "  - {key: selecting, kind: part, look: line}\n"
    "  - {key: pin, kind: part, level: 3}\n"
)


def test_speak_and_listen_unfolds_from_its_lines(tmp_path):
    """Speak & Listen (the talk panel): a low level of folded lines, the rows open, then Voice,
    the trigger word and Pin; it does not tear (it is home)."""
    p = tmp_path / "talk-panel.yaml"
    p.write_text(TALK_YAML)
    spec = load_spec(p)
    assert spec.tears is False and load_spec_default_tears(tmp_path)
    assert (U.bottom_level(spec), U.top_level(spec)) == (U.LOW_LEVEL, U.NEXT_LEVEL)
    assert U.bottom_level(TUNING_SPEC) == U.OPEN_LEVEL  # no lines: as before
    drawn = {lv: {i.key: U.drawn_as(i, lv) for i in spec.items} for lv in (1, 2, 3)}
    assert drawn[1] == dict.fromkeys(
        ("speaking", "listening", "selecting"), "folded"
    ) | dict.fromkeys(("voice", "trigger", "pin"), "")
    assert drawn[2]["speaking"] == "open" and drawn[2]["voice"] == ""
    assert set(drawn[3].values()) == {"open"}
    assert [U.clamp_level(spec, n) for n in (0, 1, 2, 3, 4)] == [1, 1, 2, 3, 3]
    assert U.clamp_level(TUNING_SPEC, 1) == U.OPEN_LEVEL
    store = Store(tmp_path / "m.json")
    U.Unfolded(1.2, "", 1).keep(store, spec.id)
    assert U.Unfolded.read(store, spec.id, U.bottom_level(spec)).level == 1
    assert U.Unfolded.read(store, spec.id).level == U.OPEN_LEVEL  # a card with no low level


def load_spec_default_tears(tmp_path) -> bool:
    p = tmp_path / "plain.yaml"
    p.write_text("id: plain\ntitle: Plain\n")
    return load_spec(p).tears


# ---- the moves (graphslice.py) and the one timing model ---------------------------------------


def test_graph_move_keeps_the_new_focus_in_place():
    before = {"f": (0, 0), "c1": (-300, -40), "c2": (-300, 40), "g": (300, -40), "h": (300, 40)}
    after = {"g": (0, 0), "f": (-300, 0), "k": (300, 0)}  # laid out round g, anywhere
    m = move(before, after, "g")
    assert set(m.stay) == {"g", "f"} and set(m.leave) == {"c1", "c2", "h"} and m.come == ("k",)
    assert m.after["g"] == m.before["g"]  # the new focus stays where it was
    assert m.after["f"][0] < m.after["g"][0] < m.after["k"][0]


def test_graph_phases_follow_tuning():
    def phases(vals):
        p = Preferences.read(lambda m, k: vals.get(k) if m == TUNING else None)
        return {x.step: x for x in p.timeline()}, p

    ph, p = phases({})
    assert (ph["travel"].start, ph["travel"].end) == (0, 600)
    assert ph["look"].start == 0 and (ph["glide"].start, ph["glide"].end) == (0, 600)
    ph, p = phases({"look": 1, "glide": 1})  # on arrival; the view glides after
    assert ph["look"].start == 600 and ph["look"].end == 900
    # after arrival the view waits for the edges too (D67's model, kept: one model, not two)
    assert ph["glide"].start == 900 + 240 and F.busy_ms(p.timeline()) == 900 + 240 + 600
    ph, _ = phases({"nodes": 1})
    assert ph["travel"].end == 0  # nodes jump: no travel
    ph, p = phases({"glide": 2})
    assert ph["glide"].end == 0 and not F.view_moves(p.glide)  # the view stays put
    _, p = phases({"revelations": 1})
    assert F.busy_ms(p.timeline()) == 0  # disabled: everything in place at once
    _, p = phases({"pace": 1000, "share:travel": 0.5})
    assert p.tuned("move") == 500 and p.tuned("glide") == 1000


def test_graph_trail_back_and_forward():
    t = Trail(["a"])
    t.go("b")
    t.go("c")
    assert t.back() == "b" and t.back() == "a" and t.back() is None
    assert t.forward() == "b"
    t.go("d")  # a new stop drops what was ahead
    assert t.stops == ["a", "b", "d"] and t.forward() is None
    assert next_stop(["b", "c"], ["a", "b"]) == "c"


def test_try_a_move_on_the_query():
    schema = Schema.from_dict(json.loads(FIXTURE.read_text()))
    q = build(
        Query.start(Terrain(schema), "Class"),
        [
            ("step", "CONTAINS", "out", "Function"),
            ("move", "c"),
            ("step", "INHERITS", "out", "Class"),
        ],
    )
    q.move("c")
    assert neighbours(q, "c") == q.children("c")
    trail = Trail()
    first = try_move(q, trail)
    assert first == q.children("c")[0] and trail.stops == ["c", first]
    q.move(first)
    second = try_move(q, trail)  # from a child: its parent was visited, so another variable
    assert second not in ("c", first)
    assert trail.back() == first


def test_the_old_name_needs_still_reads_as_only_when(tmp_path):
    p = tmp_path / "card.yaml"
    p.write_text(
        "id: c\ntitle: C\nshape: card\nplace: top-left\nitems:\n"
        "  - {key: r, kind: toggle, needs: {x: y}}\n"
    )
    assert load_spec(p).item("r").only_when == (("x", "y"),)
