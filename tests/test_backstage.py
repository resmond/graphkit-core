"""Backstage (D32): the presentation chain as a graph, fields, tunings and tuning sets."""

import pytest

from graphkit_core.backstage import (
    STAGING_TITLE,
    Backstage,
    TuningError,
    TuningStore,
    Why,
    backstage_graph,
    backstage_layout,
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
    assert shape["pose.gap"].slider and not shape["pose.stack"].slider  # stepped, not slid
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
    assert plain == {"view.layout.rank_gap", "view.layout.node_gap", "view.layout.clear_links"}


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
    assert wg.node("why").properties["rules"] == "#2"  # emphasised by the window, no edge
    assert {e.target for e in wg.edges.values() if e.type == "MATCHED"} == {
        "stage:shape",
        "stage:interest",
    }


def test_rules_are_a_chain_with_ports():
    g = backstage_graph(state())
    assert g.node("rule:0").type == "FirstRule"
    assert {g.node(f"rule:{k}").type for k in (1, 2)} == {"Rule"}
    nexts = sorted((e.source, e.target) for e in g.edges.values() if e.type == "NEXT")
    assert nexts == [("rule:0", "rule:1"), ("rule:1", "rule:2")]
    e = g.edges["next:0"]
    assert (e.source_port, e.target_port) == ("next", "previous")
    assert not [e for e in g.edges.values() if e.target.startswith("rule:") and e.type != "NEXT"]


def test_the_layout_boxes_rules_and_staging():
    g = backstage_graph(state(), shown=24)
    placed = backstage_layout(g, lambda n: (100.0, 40.0))
    assert set(placed.positions) == set(g.nodes)
    rules_box = next(b for b in placed.boxes if b.node == "stage:rules")
    staging = next(b for b in placed.boxes if b.title == STAGING_TITLE)
    inside = lambda n, b: (  # noqa: E731
        b.x0 <= placed.positions[n][0]
        and placed.positions[n][0] + 100 <= b.x1
        and b.y0 <= placed.positions[n][1]
        and placed.positions[n][1] + 40 <= b.y1
    )
    for n in ("stage:rules", "rule:0", "rule:1", "rule:2"):
        assert inside(n, rules_box)
    ys = [placed.positions[f"rule:{k}"][1] for k in range(3)]
    assert ys == sorted(ys) and len(set(ys)) == 3  # top-down, in order
    for n in ("stage:shape", "stage:camera", "stage:roll_out", "stage:steps"):
        if n in g:
            assert inside(n, staging)
    assert rules_box.x1 < staging.x0  # the chain runs left to right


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


def test_clear_links_is_a_switch_off_until_asked_for(tmp_path):
    from graphkit_core.perspective.settings import SettingsError, parse_settings

    assert not parse_settings({"layout": {"rank_gap": 200}}).clear_links  # an older file
    assert parse_settings({"layout": {"clear_links": True}}).clear_links
    for wrong in (1, 0.0, "yes", None):
        with pytest.raises(SettingsError, match="layout.clear_links: true or false"):
            parse_settings({"layout": {"clear_links": wrong}})
    shape = {f.path: f for f in fields(Backstage(), "stage:shape")}
    switch = shape["view.layout.clear_links"]
    assert (switch.kind, switch.value, switch.slider) == ("bool", False, False) and switch.help
    s, t = tune(Backstage(), "view.layout.clear_links", True)
    assert s.settings.clear_links and (t.before, t.after) == (False, True)
    with pytest.raises(TuningError, match="view.layout.clear_links"):
        tune(s, "view.layout.clear_links", 1)
    store = TuningStore(tmp_path)
    store.save("clear", [t], s)
    assert store.load("clear").backstage.settings == s.settings


# ---- walks in the backstage (D35) -------------------------------------------------------
def _walk_state():
    from graphkit_core.model import Edge, Graph, Node
    from graphkit_core.schema import probe_graph

    g = Graph()
    for f in ("f1", "f2"):
        g.add_node(Node(f, "File", f))
    for n in ("main", "a", "b", "c"):
        g.add_node(Node(n, "Function", n, {"name": n}))
    for i, (s, t) in enumerate([("main", "a"), ("main", "b"), ("a", "c")]):
        g.add_edge(Edge(f"call{i}", "CALLS", s, t))
    for n, f in (("main", "f1"), ("a", "f2"), ("b", "f2"), ("c", "f1")):
        g.add_edge(Edge(f"decl:{n}", "DECLARED_IN", n, f))
    return Backstage(schema=probe_graph(g))


def test_a_walk_starts_grows_and_ends_by_guideposts():
    from graphkit_core.backstage import guideposts

    state = _walk_state()
    posts = {p.label: p for p in guideposts(state, "stage:query")}
    assert "Walk: Function" in posts and "Walk: File" in posts
    state, t = tune(state, "walk", posts["Walk: Function"].value)
    assert t.path == "walk" and state.walk["focus"] == {"label": "Function", "limit": 10}
    g = backstage_graph(state, rings=[4])
    assert g.node("walk:focus").label == "Focus: Function"
    assert g.node("walk:focus").properties["nodes"] == 4
    assert next(e.target for e in g.edges.values() if e.source == "walk:focus") == "stage:shape"
    nexts = {p.label: p for p in guideposts(state, "walk:focus") if p.key.startswith("walk:add:")}
    assert list(nexts)[0] == "+ DECLARED_IN → (one)"  # busiest first: every Function has one
    calls = nexts["+ CALLS → (few)"]  # main calls two
    state, _ = tune(state, calls.path, calls.value)
    g = backstage_graph(state)
    step = g.node("walk:step:0")
    assert step.label == "Step 1: CALLS →" and step.properties["fan-out"].startswith("few")
    assert g.edges["then:walk:focus>walk:step:0"].properties["label"] == "CALLS → (few)"
    post = {p.label: p for p in guideposts(state, "walk:step:0")}
    assert "Reverse" in post and "− Step" in post
    state, _ = tune(state, post["Reverse"].path, post["Reverse"].value)
    assert state.walk["steps"][0]["direction"] == "in"
    state, _ = tune(state, post["− Step"].path, post["− Step"].value)
    assert state.walk["steps"] == []
    end = next(p for p in guideposts(state, "walk:focus") if p.key == "walk:end")
    state, _ = tune(state, end.path, end.value)
    assert state.walk is None


def test_a_walks_cards_offer_what_the_schema_allows():
    state = _walk_state()
    state, _ = tune(state, "walk", {"focus": {"label": "Function"}, "steps": []})
    focus = {f.path: f for f in fields(state, "walk:focus")}
    assert focus["walk.focus.label"].choices == ("Function", "File")  # most nodes first
    assert not focus["walk.focus.where.name"].set  # a property that can be added
    state, _ = tune(state, "walk.focus.where.name", "main")
    assert fields(state, "walk:focus")[1].path == "walk.focus.where.name"
    state, _ = tune(state, "walk.steps", [{"relationship": "DECLARED_IN"}])
    step = {f.path: f for f in fields(state, "walk:step:0")}
    assert step["walk.steps[0].relationship"].choices == ("DECLARED_IN", "CALLS")
    assert step["walk.steps[0].relationship"].help.startswith("one")  # each has one file
    assert step["walk.steps[0].direction"].choices == ("out", "in", "both")
    with pytest.raises(TuningError, match="DECLARED_IN goes out from here"):
        tune(state, "walk.steps[0].direction", "in")


def test_changing_a_step_keeps_the_walk_valid():
    state = _walk_state()
    walk = {
        "focus": {"label": "Function"},
        "steps": [{"relationship": "CALLS"}, {"relationship": "DECLARED_IN"}],
    }
    state, _ = tune(state, "walk", walk)
    # from Function, DECLARED_IN leads to File; nothing leaves File by DECLARED_IN outwards,
    # so the later step that no longer fits is dropped
    state, _ = tune(state, "walk.steps[0].relationship", "DECLARED_IN")
    assert [s["relationship"] for s in state.walk["steps"]] == ["DECLARED_IN"]
    with pytest.raises(TuningError, match="no walk in use"):
        tune(_walk_state(), "walk.focus.limit", 5)


def test_edge_labels_say_counts_and_what_an_edge_says_outright():
    from graphkit_core.model import EdgeType, TypeRegistry, edge_label

    types = TypeRegistry()
    types.add_edge_type(EdgeType("CALLS", "calls"))
    types.add_edge_type(EdgeType("NEXT", "next", style={"label": "always"}))
    calls = [Edge(f"c{k}", "CALLS", "a", "b") for k in range(3)]
    assert edge_label(calls[:1], types).text == "calls" and not edge_label(calls[:1], types).always
    assert (edge_label(calls, types).text, edge_label(calls, types).always) == ("×3 calls", True)
    mixed = [calls[0], Edge("n", "NEXT", "a", "b")]
    assert edge_label(mixed, types).text == "×2"
    assert edge_label([Edge("n", "NEXT", "a", "b")], types).always
    types.add_edge_type(EdgeType("THEN", "then", style={"label": "never"}))
    assert edge_label([Edge("t", "THEN", "a", "b")], types).text == ""
    said = Edge("s", "THEN", "a", "b", {"label": "CALLS → (few)"})
    assert edge_label([said]).text == "CALLS → (few)" and edge_label([said]).always


def test_a_selected_edge_offers_walks_and_rules():
    from graphkit_core.backstage import EdgeWhy, guideposts

    calls = EdgeWhy("CALLS", "main", "a", "main", "a", "Function", "Function")
    state = _walk_state()
    g = backstage_graph(state, edge=calls)
    assert g.node("edge").label == "Edge: main CALLS a" and g.node("edge").type == "Edge"
    posts = {p.key: p for p in guideposts(state, "edge", edge=calls)}
    walk = posts["edge:walk:from"].value
    assert walk == {
        "focus": {"label": "Function", "ids": ["main"]},
        "steps": [{"relationship": "CALLS", "direction": "out"}],
    }
    assert posts["edge:walk:to"].value["steps"][0]["direction"] == "in"
    assert not posts["edge:rule"].enabled  # no perspective: no rules
    state, _ = tune(state, "walk", walk)
    on = {p.key: p for p in guideposts(state, "edge", edge=calls)}
    assert on["edge:walk:on:out"].value["steps"][1] == {"relationship": "CALLS", "direction": "out"}
    nonsense = EdgeWhy("OWNS", "main", "a")  # not in the schema: no walk offered
    assert not [k for k in (p.key for p in guideposts(state, "edge", edge=nonsense)) if "walk" in k]
    # with a perspective: add the type's rule, then go to it, and hide the type through it
    s = Backstage(to_dict(parse(POSED)), schema=state.schema)
    inh = EdgeWhy("INHERITS", "a", "b")
    add = {p.key: p for p in guideposts(s, "edge", edge=inh)}["edge:rule"]
    s, _ = tune(s, add.path, add.value)
    k = len(s.perspective["rules"]) - 1
    posts = {p.key: p for p in guideposts(s, "edge", edge=inh)}
    assert posts[f"go:rule:{k}"].select == f"rule:{k}"
    s, _ = tune(s, posts["edge:hide"].path, posts["edge:hide"].value)
    assert s.perspective["rules"][k]["opacity"] == 0.06
    assert not {p.key: p for p in guideposts(s, "edge", edge=inh)}["edge:hide"].enabled


def test_tuning_the_view_keeps_the_walk():
    state = _walk_state()
    state, _ = tune(state, "walk", {"focus": {"label": "Function"}, "steps": []})
    state, _ = tune(state, "view.steps.in", 300)
    assert state.walk is not None and state.schema is not None


# ---- traces (D35, slice 3) ---------------------------------------------------------------
def _walked():
    from graphkit_core.model import Edge, Graph, Node
    from graphkit_core.schema import parse_walk, run_walk

    state = _walk_state()
    g = Graph()
    for f in ("f1", "f2"):
        g.add_node(Node(f, "File", f))
    for n in ("main", "a", "b", "c"):
        g.add_node(Node(n, "Function", n, {"name": n}))
    for i, (s, t) in enumerate([("main", "a"), ("main", "b"), ("a", "c")]):
        g.add_edge(Edge(f"call{i}", "CALLS", s, t))
    for n, f in (("main", "f1"), ("a", "f2"), ("b", "f2"), ("c", "f1")):
        g.add_edge(Edge(f"decl:{n}", "DECLARED_IN", n, f))
    walk = {
        "focus": {"label": "Function", "where": {"name": "main"}},
        "steps": [{"relationship": "CALLS"}, {"relationship": "CALLS"}],
    }
    state, _ = tune(state, "walk", walk)
    rings, _, _ = run_walk(g, parse_walk(state.walk))
    return state, g, rings


def test_a_trace_follows_the_walk_back_to_its_focus():
    from graphkit_core.backstage import trace, trace_graph, trace_parts

    state, g, rings = _walked()
    assert rings == {"main": 0, "a": 1, "b": 1, "c": 2}
    why = Why("c", "c", rules=(1,), form="name")
    t = trace(state, g, rings, "c", why)
    assert [(s.node, s.ring, s.via) for s in t.stops] == [
        ("main", 0, ""),
        ("a", 1, "CALLS →"),
        ("c", 2, "CALLS →"),
    ]
    assert trace_parts(t) == ["walk:focus", "walk:step:0", "walk:step:1", "rule:1"]
    tg = trace_graph(t)
    assert tg.edges["led:2"].properties["label"] == "CALLS →" and "trace:look" in tg
    g.remove_edge("call0")  # the way back is no longer shown: a gap
    gap = trace(state, g, rings, "c")
    assert [s.gap for s in gap.stops] == [True, False, False]


def test_a_trace_without_a_walk_starts_at_the_query():
    from graphkit_core.backstage import trace, trace_parts

    g = Graph()
    g.add_node(Node("lib", "Component", "Coin3D"))
    t = trace(state(), g, {}, "lib")
    assert [s.label for s in t.stops] == ["Query: library_callers", "Coin3D"]
    assert trace_parts(t) == ["stage:query"]


def test_trace_guideposts_walk_from_step_on_and_exclude():
    from graphkit_core.backstage import trace, trace_posts

    state, g, rings = _walked()
    t = trace(state, g, rings, "c")
    last = {p.key: p for p in trace_posts(state, t, "trace:2")}
    assert last["go:walk:step:1"].label == "Step 2 card"
    assert last["trace:walk"].value == {"focus": {"label": "Function", "ids": ["c"]}, "steps": []}
    assert any(k.startswith("trace:step:CALLS") for k in last)  # on from the last ring
    middle = {p.key for p in trace_posts(state, t, "trace:1")}
    assert not any(k.startswith("trace:step:") for k in middle)  # only from the last ring
    assert "trace:exclude" not in {p.key for p in trace_posts(state, t, "trace:0")}  # the focus
    state, _ = tune(state, last["trace:exclude"].path, last["trace:exclude"].value)
    from graphkit_core.schema import parse_walk, run_walk

    assert state.walk["skip"] == ["c"]
    assert "c" not in run_walk(g, parse_walk(state.walk))[0]
