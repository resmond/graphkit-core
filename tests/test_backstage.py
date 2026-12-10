"""Backstage (D32): the presentation chain as a graph, fields, tunings and tuning sets."""

import pytest

from graphkit_core.backstage import (
    Backstage,
    TuningError,
    TuningStore,
    Why,
    backstage_graph,
    fields,
    parse_input,
    split,
    tune,
    value_at,
)
from graphkit_core.backstage.tuning import CHANNELS
from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective import (
    PerspectiveError,
    SettingsError,
    ViewSettings,
    parse,
    parse_settings,
    resolve,
    to_dict,
)
from graphkit_core.perspective.format import _check_channel

POSED = {
    "name": "called-by",
    "selection": {"query": "library_callers", "args": {"key": "coin", "members": 24}},
    "interest": {"focus": ["lib"], "context": 2},
    "rules": [
        {"match": {"type": "Component"}, "form": "name", "color": "#c47a2c"},
        {"match": {"edge": "CALLS"}, "style": "dotted", "opacity": 0.5},
        {"match": {"type": "Area"}, "opacity": 0.8},
    ],
    "pose": {"focus": "lib", "face": "bottom", "spacing": {"x": 190, "y": 62}, "gap": 190},
}


def state() -> Backstage:
    return Backstage(to_dict(parse(POSED)))


def test_paths():
    assert split("rules[3].opacity") == ["rules", 3, "opacity"]
    assert split("view.steps.move") == ["view", "steps", "move"]
    for bad in ("", "a..b", ".a", "a[x]", "a["):
        with pytest.raises(TuningError):
            split(bad)


def test_the_chain_in_the_order_it_acts():
    g = backstage_graph(state(), shown=24)
    chain = ["stage:query", "stage:interest", "stage:rules", "stage:shape", "stage:camera"]
    chain = [c for c in chain if c in g] + ["stage:roll_out", "stage:steps"]
    for a, b in zip(chain, chain[1:], strict=False):
        assert g.edges[f"then:{a}>{b}"].type == "THEN"
    assert g.node("stage:query").label == "Query: library_callers"
    assert g.node("stage:query").properties["args.members"] == 24
    assert g.node("stage:shape").label == "Pose: lib on the bottom"
    assert g.node("rule:1").label == "#1 edge=CALLS → style, opacity"
    plain = backstage_graph(Backstage(), shown=5)
    assert plain.node("stage:shape").label == "Layered layout"
    assert "stage:rules" not in plain


def test_fields_carry_the_parsers_limits():
    s = state()
    shape = {f.path: f for f in fields(s, "stage:shape")}
    assert shape["pose.face"].choices == ("top", "bottom", "left", "right")
    assert (shape["pose.gap"].lo, shape["pose.gap"].hi) == (20, 5000)
    assert shape["pose.stack"].kind == "whole"
    rule = {f.path: f for f in fields(s, "rule:1")}  # an edge rule: its three channels
    assert set(rule) == {"rules[1].color", "rules[1].style", "rules[1].opacity"}
    assert rule["rules[1].style"].set and not rule["rules[1].color"].set
    assert "azure" in rule["rules[1].color"].choices  # the palette's names
    node_rule = {f.path: f for f in fields(s, "rule:0")}
    assert node_rule["rules[0].emphasis"].choices[0] == "none"
    assert not node_rule["rules[0].emphasis"].set
    query = {f.path: f for f in fields(s, "stage:query")}
    assert query["selection.args.members"].kind == "whole"
    steps = {f.path: f.value for f in fields(s, "stage:steps")}
    assert steps == {"view.steps.out": 1000, "view.steps.move": 1000, "view.steps.in": 1000}
    plain = {f.path for f in fields(Backstage(), "stage:shape")}
    assert plain == {"view.layout.rank_gap", "view.layout.node_gap"}


@pytest.mark.parametrize("channel", [c for c, spec in CHANNELS.items() if spec[0] == "number"])
def test_channel_ranges_agree_with_the_parser(channel):
    _, lo, hi, _ = CHANNELS[channel]
    _check_channel("x", "node", channel, lo)
    _check_channel("x", "node", channel, hi)
    with pytest.raises(PerspectiveError):
        _check_channel("x", "node", channel, hi + 0.01)


def test_a_tuning_is_checked_whole_and_recorded():
    s = state()
    s2, t = tune(s, "pose.gap", 260)
    assert value_at(s2, "pose.gap") == 260 and value_at(s, "pose.gap") == 190
    assert (t.path, t.before, t.after, t.perspective) == ("pose.gap", 190.0, 260, "called-by")
    assert parse(s2.perspective).pose.gap == 260
    with pytest.raises(TuningError, match="pose.gap"):
        tune(s, "pose.gap", 5)  # below the parser's floor
    with pytest.raises(TuningError, match="rules\\[0\\].form"):
        tune(s, "rules[0].form", "blob")
    s3, _ = tune(s, "rules[2].opacity", 0.3)
    assert parse(s3.perspective).rules[2].set["opacity"] == 0.3
    s4, t4 = tune(s, "view.steps.move", 600)
    assert s4.settings.phase_ms == (1000, 600, 1000) and t4.perspective is None
    with pytest.raises(TuningError, match="keep_scale"):
        tune(s, "view.roll_out.keep_scale", 5.0)  # above roll_out_scale
    with pytest.raises(TuningError, match="no perspective"):
        tune(Backstage(), "pose.gap", 200)


def test_view_settings_round_trip_and_limits():
    s = ViewSettings()
    assert parse_settings(s.to_dict()) == s
    with pytest.raises(SettingsError, match="steps.move"):
        parse_settings({"steps": {"move": -1}})
    with pytest.raises(SettingsError, match="unknown"):
        parse_settings({"colour": {}})


def test_typed_input():
    s = state()
    members = next(f for f in fields(s, "stage:query") if f.path == "selection.args.members")
    assert parse_input(members, " 12 ") == 12
    with pytest.raises(TuningError):
        parse_input(members, "many")


def test_why_links_the_rules_that_matched():
    g = Graph()
    g.add_node(Node("lib", "Component", "Coin3D"))
    g.add_node(Node("a", "Area", "Gui/Inventor"))
    g.add_edge(Edge("e", "CALLS_INTO", "a", "lib", source_port=None, target_port="Fields"))
    looks = resolve(parse(POSED), g)
    a = looks.nodes["a"]
    assert a.rules == (2,) and a.port == "Fields" and a.tier == "context"
    why = Why("a", "Gui/Inventor", a.rules, a.tier, a.distance, a.port, a.form)
    wg = backstage_graph(state(), why=why)
    assert wg.node("why").properties["under port"] == "Fields"
    assert {e.target for e in wg.edges.values() if e.type == "MATCHED"} == {
        "rule:2",
        "stage:shape",
        "stage:interest",
    }


def test_a_tuning_set_is_saved_and_read_back(tmp_path):
    s = state()
    s, t1 = tune(s, "pose.clear.x", 120)
    s, t2 = tune(s, "view.steps.in", 400)
    s, t3 = tune(s, "pose.clear.x", 140)
    store = TuningStore(tmp_path)
    path = store.save("Coin3D, roomier", [t1, t2, t3], s, "wider columns")
    assert path.name == "coin3d-roomier.toml" and store.names() == ["coin3d-roomier"]
    back = store.load("coin3d-roomier")
    assert [t.path for t in back.tunings] == ["pose.clear.x", "view.steps.in", "pose.clear.x"]
    assert back.backstage.settings.phase_ms == (1000, 1000, 400)
    assert parse(back.backstage.perspective).pose.clear["x"] == 140
    assert back.describe()["paths"] == {"pose.clear.x": 2, "view.steps.in": 1}
    with pytest.raises(FileExistsError):
        store.save("Coin3D, roomier", [], s)


def test_a_channel_is_added_and_taken_away():
    s = state()
    s2, t = tune(s, "rules[0].emphasis", "halo")
    assert t.before is None and parse(s2.perspective).rules[0].set["emphasis"] == "halo"
    s3, t3 = tune(s2, "rules[0].emphasis", None)
    assert t3.after is None and "emphasis" not in parse(s3.perspective).rules[0].set
    with pytest.raises(TuningError, match="sets no channel"):
        tune(s, "rules[2].opacity", None)  # its only channel


def test_guideposts_lead_on_and_offer_quick_settings():
    from graphkit_core.backstage import guideposts

    s = state()
    shape = {g.label: g for g in guideposts(s, "stage:shape")}
    assert shape["← Rules (3)"].select == "stage:rules" and shape["Roll-out →"].select
    assert not shape["Focus bottom"].enabled and shape["Focus left"].value == "left"
    rule = {g.label: g for g in guideposts(s, "rule:0")}
    assert rule["Halo"].path == "rules[0].emphasis" and not rule["No emphasis"].enabled
    assert "Halo" not in {g.label for g in guideposts(s, "rule:1")}  # an edge rule
    steps = {g.label: g for g in guideposts(s, "stage:steps")}
    s2, _ = tune(s, steps["Brisk"].path, steps["Brisk"].value)
    assert s2.settings.phase_ms == (300, 400, 300)
    why = Why("a", "A", (2,), port="Fields")
    assert [g.select for g in guideposts(s, "why", why)] == ["rule:2", "stage:shape"]


def test_settings_saved_before_the_rename_still_load():
    from graphkit_core.perspective.settings import parse_settings

    assert parse_settings({"layout": {"layer_gap": 220}}).rank_gap == 220  # D34: now rank_gap
