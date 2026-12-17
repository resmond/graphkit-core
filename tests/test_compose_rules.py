"""Composite rules, rule sets, specificity, the loop guard, the exception hook and the code a
view proposes (D65), on Materials.add's control flow (a fixture)."""

from pathlib import Path

import pytest
import yaml

from graphkit_core.live import LiveGraph
from graphkit_core.model import Edge, Graph, Node, NodeType, TypeRegistry
from graphkit_core.near_miss_tools import near_miss_tools
from graphkit_core.perspective import (
    PerspectiveError,
    composed,
    dumps,
    load,
    loads,
    parse,
    resolve,
    show_in,
    to_dict,
)
from graphkit_core.perspective.arrange import make_room
from graphkit_core.perspective.compose_rules import PRESENTED, parse_composites
from graphkit_core.perspective.exception_hook import ExceptionHook, ExceptionHookError
from graphkit_core.perspective.propose import code_order, proposal_for

FIXTURES = Path(__file__).parent / "fixtures"


def flow_graph() -> Graph:
    """The fixture as a graph: a node per block, an edge per link (its type: yes, no, then)."""
    data = yaml.safe_load((FIXTURES / "materials-add-flow.yaml").read_text(encoding="utf-8"))
    g = Graph()
    for i, n in data["nodes"].items():
        props = {k: v for k, v in n.items() if k not in ("type", "name")}
        g.add_node(Node(i, n["type"], n["name"], props))
    for a, link, b in data["links"]:
        g.add_edge(Edge(f"{a}-{link}-{b}", link, a, b))
    return g


@pytest.fixture
def graph() -> Graph:
    return flow_graph()


@pytest.fixture
def perspective():
    return load(FIXTURES / "materials-add.toml")


def rows_of(outcome, node: str) -> list[dict]:
    return outcome.graph.node(node).properties[PRESENTED]["rows"]


# ---- the four rule sets ----------------------------------------------------------------------
def test_as_written_shows_the_facts(graph, perspective):
    out = composed(graph, perspective.choose("as-written").composing)
    assert len(out.graph) == 27 and not out.applied and not out.near
    assert out.graph is not graph


def test_check_then_do(graph, perspective):
    out = composed(graph, perspective.choose("check-then-do").composing)
    assert len(out.graph) == 17
    box = out.graph.node("checks-first:body-0")
    assert box.label == "Checks before writing" and box.computed and box.type == "Group"
    rows = rows_of(out, "checks-first:body-0")
    assert [r["text"] for r in rows] == [
        "no title?",
        "type unknown?",
        "checks check_label, check_format, check_native, check_text",
        "no work item?",
    ]
    assert all(r["mark"] == "raise" for r in rows)
    assert rows[2]["folds"][-1].startswith("may raise inside check_label")
    assert out.near == ()
    # what led in leads to the box, and the box leads on to the first change
    assert out.graph.neighbors("checks-first:body-0", "in") == ["entry", "inputs-checked"]
    assert out.graph.neighbors("checks-first:body-0", "out") == ["body-8"]
    assert len(graph) == 27 and "body-0" in graph  # the facts stay whole (D56)
    assert out.applied[0].provenance == "owner, 2026-12-17"


def test_main_path(graph, perspective):
    out = composed(graph, perspective.choose("main-path").composing)
    assert len(out.graph) == 23
    (made,) = out.made("ways-out")
    box = out.graph.node(made)
    assert box.label == "Ways it fails" and box.properties["column"] == 1.9
    assert [r["text"] for r in rows_of(out, made)] == [
        "no title?",
        "type unknown?",
        "check_native fails",
        "no work item?",
    ]
    assert out.near == ()


def test_fail_fast_moves_the_work_item_check_up(graph, perspective):
    out = composed(graph, perspective.choose("fail-fast").composing)
    rows = rows_of(out, "checks-cheapest-first:body-0")
    assert out.graph.node("checks-cheapest-first:body-0").label == "Checks, cheapest first"
    assert [r["text"] for r in rows][:3] == ["no title?", "type unknown?", "no work item?"]
    assert [r.get("moved") for r in rows] == [None, None, "up", None]
    assert rows[2]["was"] == 3


def test_like_builds_on_another_rule(perspective):
    base, cheap = (
        perspective.composite("checks-first"),
        perspective.composite("checks-cheapest-first"),
    )
    assert cheap.like == "checks-first" and cheap.match == base.match
    assert cheap.present["order"] == "cheapest-first" and cheap.present["mark"] == "raise"


def test_rule_sets_offered_by_the_types_present(graph, perspective):
    types = {n.type for n in graph.nodes.values()}
    assert [s.name for s in perspective.rule_sets if s.fits(types)] == [
        "as-written",
        "check-then-do",
        "main-path",
        "fail-fast",
    ]
    assert not perspective.rule_set("main-path").fits({"Start"})
    assert perspective.rule_set("fail-fast").intent.startswith("the checks in the order")


# ---- the code a view proposes --------------------------------------------------------------
SOURCE = """class Materials:
    def other(self):
        if not title:
            pass

    def add(self, item_id, title, text, fmt, type, label):
        title = title.strip()
        if not title:
            raise MaterialError("a material needs a title")
        if type not in TYPES:
            raise MaterialError(f"type is one of {', '.join(TYPES)}, not {type!r}")
        label = check_label(label)
        fmt = check_format(fmt, native=isinstance(text, bytes))
        if isinstance(text, bytes):
            data = text
        else:
            data = check_text(text, title).encode("utf-8")
        if not (self.root / item_id).is_dir():
            raise MaterialError(f"no work item {item_id!r}")
        return data
"""


def test_fail_fast_proposes_the_code_in_its_order(graph, perspective):
    chosen = perspective.choose("fail-fast")
    out = composed(graph, chosen.composing)
    read = []
    proposal = proposal_for(chosen.chosen_set, out, lambda f: read.append(f) or SOURCE)
    assert read == ["~/src/graphkit-core/src/graphkit_core/work_items/materials.py"]
    assert "'no work item?' (2 lines) moved before `label = check_label(label)`" in proposal.said
    lines = proposal.diff.splitlines()
    assert lines[0] == "--- a/materials.py"
    assert "+        if not (self.root / item_id).is_dir():" in lines
    assert "-        if not (self.root / item_id).is_dir():" in lines
    moved = SOURCE.splitlines()
    i = moved.index("        if not (self.root / item_id).is_dir():")
    # applied by hand, the diff's order: the work item check before the label check
    new = [*moved[:11], *moved[i : i + 2], *moved[11:i], *moved[i + 2 :]]
    assert new.index("        if not (self.root / item_id).is_dir():") < new.index(
        "        label = check_label(label)"
    )
    # nothing to propose where nothing moved, or where the set proposes nothing
    plain = perspective.choose("check-then-do")
    assert proposal_for(plain.chosen_set, composed(graph, plain.composing), str) is None


def test_code_order_with_nothing_moved_is_no_change():
    rows = [{"text": "a", "first_line": "x = 1", "last_line": "x = 1"}]
    p = code_order("def f():\n    x = 1\n", "def f(", rows)
    assert p.diff == "" and p.said == ""


# ---- specificity and intent ----------------------------------------------------------------
def test_specificity_is_order_free():
    g = Graph()
    g.add_node(Node("a", "Decision", "a", labels=("Decision", "Block")))
    g.add_node(Node("b", "Decision", "b"))
    g.add_node(Node("c", "Step", "c"))
    rules = [
        {"match": {"id": "a"}, "color": "#111111"},
        {"match": {"type": "Decision"}, "color": "#222222"},
        {"match": {"supertype": "Block"}, "color": "#333333"},
        {"match": {}, "color": "#444444"},
    ]
    for order in (rules, rules[::-1], [rules[2], rules[0], rules[3], rules[1]]):
        looks = resolve(parse({"name": "x", "rules": order}), g).nodes
        assert (looks["a"].color, looks["b"].color, looks["c"].color) == (
            "#111111",
            "#222222",
            "#444444",
        )
    # a supertype from the type registry, followed up
    types = TypeRegistry(
        [
            NodeType("Step", style={"supertype": "Block"}),
            NodeType("Block", style={"supertype": "X"}),
        ]
    )
    p = parse({"name": "x", "rules": [{"match": {"supertype": "X"}, "color": "#555555"}]})
    assert resolve(p, g, types).nodes["c"].color == "#555555"


def test_a_condition_beats_a_type_as_in_css():
    """A rule that picks out fewer nodes wins: a later `where` over an earlier type rule, and the
    same either way round (the journeys' components perspective keeps its cards)."""
    g = Graph()
    g.add_node(Node("app", "Component", "app", {"layer": "1 Application"}))
    g.add_node(Node("lib", "Component", "lib", {"layer": "4 Bundled libraries"}))
    rules = [
        {"match": {"type": "Component"}, "form": "name"},
        {"match": {"where": {"layer": "1 Application"}}, "form": "card"},
        {"match": {"id": "app"}, "color": "#123456"},
        {"match": {"selected": False}, "color": "#654321"},
    ]
    for order in (rules, rules[::-1]):
        looks = resolve(parse({"name": "x", "rules": order}), g).nodes
        assert (looks["app"].form, looks["lib"].form) == ("card", "name")
        assert looks["app"].color == "#123456"  # an id beats a condition


def test_the_layer_decides_between_equals_and_intent_is_matched():
    g = Graph()
    g.add_node(Node("a", "Decision", "a"))
    p = parse(
        {
            "name": "x",
            "rules": [
                {"match": {"type": "Decision"}, "color": "#111111"},
                {"match": {"intent": "loud"}, "emphasis": "halo"},
            ],
            "rule_sets": [
                {
                    "name": "loud",
                    "rules": [{"match": {"type": "Decision"}, "color": "#999999"}],
                },
                {
                    "name": "mine",
                    "layer": "graph-type",
                    "rules": [{"match": {"type": "Decision"}, "color": "#999999"}],
                },
            ],
        }
    )
    assert resolve(p, g).nodes["a"].color == "#111111"  # nothing chosen
    loud = resolve(p.choose("loud"), g).nodes["a"]
    assert loud.color == "#999999" and loud.emphasis == "halo"
    # the same layer as the perspective's own: the file's order between equals
    assert resolve(p.choose("mine"), g).nodes["a"].emphasis == "none"
    # the live graph has the intent in its situation, and asks the looks again when it changes
    live = LiveGraph(g)
    live.look_from(p.choose("loud"))
    assert live.situation.intent == "loud" and live.nodes["a"].look.emphasis == "halo"
    live.look_from(p)
    assert live.situation.intent is None and live.nodes["a"].look.emphasis == "none"


# ---- the loop guard ------------------------------------------------------------------------
def rule(name, types, form_type="Group"):
    return {
        "name": name,
        "match": {"pattern": "of-type", "types": types},
        "gather": {"how": "each", "min": 1},
        "present": {"form": "repeat", "label": name, "type": form_type},
    }


def test_a_rule_never_matches_what_its_own_pass_made(graph):
    (r,) = parse_composites([rule("all", ["Raise", "Group"])])
    out = composed(graph, [r])
    assert len(out.applied) == 1 and out.passes == 2 and out.stopped == ""


def test_the_passes_stop_at_a_limit_and_say_so(graph):
    rules = parse_composites(
        [rule("ping", ["Raise", "Pong"], "Ping"), rule("pong", ["Ping"], "Pong")]
    )
    out = composed(graph, rules, limit=4)
    assert out.passes == 4 and len(out.applied) == 4
    assert out.stopped == "stopped after 4 passes; still matching: ping"


def test_rules_claiming_the_same_nodes_are_settled_by_size_not_order(graph):
    a = rule("a-few", ["Raise"])
    b = {**rule("b-more", ["Raise", "Handler"])}
    for rules in ([a, b], [b, a]):
        out = composed(graph, parse_composites(rules))
        assert [x.rule for x in out.applied] == ["b-more"]
        assert {n.rule for n in out.near} == set()  # the raises are gone: no near miss left


# ---- near misses and the exception hook ----------------------------------------------------
def leading(perspective):
    """checks-first as it was before the owner widened it: the guards in a run from the start."""
    raw = to_dict(perspective)["compose"][0]
    raw["gather"] = {"how": "leading-run", "from": "Start", "min": 2}
    raw["near_miss"] = {"why": "a guard, but not in the run at the start"}
    return parse_composites([raw])


def test_a_near_miss_is_journalled_once(graph, perspective, tmp_path):
    out = composed(graph, leading(perspective))
    assert [(n.rule, n.node, n.label) for n in out.near] == [
        ("checks-first", "body-7", "no work item?")
    ]
    assert out.near[0].why == "a guard, but not in the run at the start"
    hook = ExceptionHook(tmp_path / "state" / "near-misses.yaml")
    assert hook.journal(out.near, "materials-add") == 1
    assert hook.journal(composed(graph, leading(perspective)).near, "materials-add") == 0
    (entry,) = hook.entries(waiting=True)
    assert entry["node"] == "body-7" and entry["review"] is None
    hook.review("checks-first", "body-7", "note", "a sanity check?", by="owner")
    assert len(hook.entries(waiting=True)) == 1  # a note leaves it waiting
    hook.review("checks-first", "body-7", "widen-rule", by="owner")
    assert hook.entries(waiting=True) == []
    (entry,) = hook.entries()
    assert entry["review"]["verdict"] == "widen-rule"
    assert entry["review"]["notes"] == [{"by": "owner", "text": "a sanity check?"}]
    with pytest.raises(ExceptionHookError, match="one of keep-out"):
        hook.review("checks-first", "body-7", "ignore")
    with pytest.raises(ExceptionHookError, match="no near miss"):
        hook.review("checks-first", "body-0", "keep-out")


def test_the_tools_read_and_review_the_hook(graph, perspective, tmp_path):
    hook = ExceptionHook(tmp_path / "near-misses.yaml")
    hook.journal(composed(graph, leading(perspective)).near)
    tools = {t.name: t for t in near_miss_tools(lambda: hook, lambda: "Claude")}
    assert tools["near_misses"].side_effect == "read"
    assert tools["review_near_miss"].needs_approval
    assert tools["near_misses"].handler()["count"] == 1
    tools["review_near_miss"].handler("checks-first", "body-7", "keep-out")
    assert tools["near_misses"].handler()["count"] == 0
    assert tools["near_misses"].handler(waiting=False)["near_misses"][0]["review"]["by"] == "Claude"


# ---- the looks of a composed graph; showing it ---------------------------------------------
def test_looks_of_a_composed_graph(graph, perspective):
    chosen = perspective.choose("check-then-do")
    out = composed(graph, chosen.composing)
    looks = resolve(chosen, out.graph).nodes
    box = looks["checks-first:body-0"]
    assert box.form == "repeat" and box.rule == "checks-first" and box.color == "#4a5560"
    assert [r.text for r in box.rows][0] == "no title?" and box.rows[0].mark == "raise"
    assert looks["body-8"].outline == "diamond" and looks["entry"].outline == "pill"
    assert looks["body-18"].outline == "cylinder" and looks["body-8"].note.endswith(
        "if not shared:"
    )
    assert looks["body-8"].border_color == "#3f8a5b"


def test_a_decision_is_entered_at_its_top_and_note_lines_face(graph, perspective):
    looks = resolve(perspective, graph)
    assert looks.nodes["body-8"].entry == "top" and looks.nodes["entry"].entry == "facing"
    at = [e.id for e in graph.edges.values() if e.type == "at"]
    path = [e.id for e in graph.edges.values() if e.type != "at"]
    assert at and all(looks.edges[e].attach == "facing" for e in at)
    assert all(looks.edges[e].attach is None for e in path)


def test_entry_and_attach_round_trip(perspective):
    again = loads(dumps(to_dict(perspective)))
    sets = [dict(r.set) for r in again.rules]
    assert {"outline": "diamond", "entry": "top"} in sets and {"attach": "facing"} in sets


def test_show_in_brings_a_view_graph_there_and_back(graph, perspective):
    view = flow_graph()
    events = []
    view.subscribe(events.append)
    out = composed(graph, perspective.choose("main-path").composing)
    show_in(view, out.graph)
    assert set(view.nodes) == set(out.graph.nodes) and set(view.edges) == set(out.graph.edges)
    assert len(events) == 1  # one change
    show_in(view, graph)
    assert set(view.nodes) == set(graph.nodes) and set(view.edges) == set(graph.edges)


# ---- the file form -------------------------------------------------------------------------
def test_rule_sets_and_composites_round_trip(perspective):
    again = loads(dumps(to_dict(perspective)))
    assert again.rule_sets == perspective.rule_sets
    assert [c.to_dict() for c in again.composites] == [c.to_dict() for c in perspective.composites]
    assert again.provenance == perspective.provenance
    assert again.arrangement == perspective.arrangement


@pytest.mark.parametrize(
    ("data", "where"),
    [
        ({"rules": [{"outline": "star"}]}, "rules[0].outline: one of box"),
        ({"rules": [{"entry": "middle"}]}, "rules[0].entry: one of facing, top"),
        ({"rules": [{"match": {"edge": "at"}, "attach": "top"}]}, "rules[0].attach: one of"),
        ({"rules": [{"match": {"edge": "at"}, "entry": "top"}]}, "not a edge channel"),
        ({"rule_sets": [{"name": "s", "compose": ["nope"]}]}, "no composite rule 'nope'"),
        ({"rule_sets": [{"name": "s"}, {"name": "s"}]}, "twice"),
        ({"rule_sets": [{"name": "s", "layer": "top"}]}, "rule_sets[0].layer"),
        ({"rule_sets": [{"name": "s", "propose": {"kind": "x"}}]}, "rule_sets[0].propose"),
        ({"compose": [{"name": "c", "match": {"pattern": "star"}}]}, "compose[0].match.pattern"),
        ({"compose": [{"name": "c", "like": "d"}]}, "no composite rule 'd'"),
        (
            {"compose": [{"name": "c", "like": "d"}, {"name": "d", "like": "c"}]},
            "goes round",
        ),
    ],
)
def test_errors_say_where(data, where):
    with pytest.raises(PerspectiveError, match=where.replace("[", r"\[").replace("]", r"\]")):
        parse({"name": "x", **data})


# ---- a layout that knows heights -----------------------------------------------------------
def test_room_is_made_below_a_tall_node():
    pos = {
        "a": (0.0, 0.0, 0.0),
        "b": (0.0, 100.0, 0.0),
        "c": (0.0, 200.0, 0.0),
        "d": (500.0, 100.0, 0.0),
    }
    small = {"a": (100, 40), "b": (100, 40), "c": (100, 40), "d": (100, 40)}
    assert make_room(pos, small.get) == pos  # room enough: nothing moves
    tall = {**small, "b": (100, 240)}
    out = make_room(pos, tall.get)
    assert out["a"] == pos["a"]
    # b's top clears a's bottom (20) by the gap; c clears b; d rides with its row
    assert out["b"][1] - 120 == pytest.approx(20 + 18)
    assert out["c"][1] - 20 == pytest.approx(out["b"][1] + 120 + 18)
    assert out["d"][1] == out["b"][1]


def test_the_arrangement_makes_room_when_asked(graph, perspective):
    sizes = {i: (120.0, 60.0) for i in graph.nodes}
    sizes["body-0"] = (120.0, 400.0)
    looks = resolve(perspective, graph, size=lambda i: sizes[i]).nodes
    assert looks["body-3"].position[1] > looks["body-0"].position[1] + 200
    plain = load(FIXTURES / "materials-add.toml")
    assert plain.arrangement.room and plain.arrangement.axes["y"].unit == 1


# ---- reflow: the layout follows the presentation -------------------------------------------
def drawn(graph: Graph):
    """Sizes as a view draws them: 40 high, a repeat box 40 plus 24 a row."""

    def size(i):
        presented = graph.nodes[i].properties.get(PRESENTED)
        rows = len(presented["rows"]) if isinstance(presented, dict) else 0
        return (140.0, 40.0 + 24.0 * rows)

    return size


@pytest.mark.parametrize("name", ["as-written", "check-then-do", "main-path", "fail-fast"])
def test_empty_rows_collapse_for_every_rule_set(graph, perspective, name):
    chosen = perspective.choose(name)
    shown = composed(graph, chosen.composing).graph
    looks = resolve(chosen, shown, size=drawn(shown)).nodes
    pitch = perspective.arrangement.spacing["y"]
    rows = sorted({round(look.position[1], 3) for look in looks.values()})
    # no step between two shown rows is wider than one spacing, unless the lower row is as
    # high as it can be: a node of it just clears a node above it by the normal gap
    size = drawn(shown)
    normal = pitch - 40.0
    at = {i: k.position for i, k in looks.items()}

    def tight(y):
        for i, p in at.items():
            if round(p[1], 3) != y:
                continue
            top = p[1] - size(i)[1] / 2
            for j, q in at.items():
                across = abs(p[0] - q[0]) < (size(i)[0] + size(j)[0]) / 2
                if q[1] < p[1] and across and abs(top - q[1] - size(j)[1] / 2 - normal) < 1:
                    return True
        return False

    for upper, lower in zip(rows, rows[1:], strict=False):
        assert lower - upper <= pitch + 1e-6 or tight(lower), (name, upper, lower)


def test_check_then_do_leaves_no_band_between_the_checks_and_private(graph, perspective):
    chosen = perspective.choose("check-then-do")
    shown = composed(graph, chosen.composing).graph
    size = drawn(shown)
    looks = resolve(chosen, shown, size=size).nodes
    box, private = "checks-first:body-0", "body-8"
    bottom = looks[box].position[1] + size(box)[1] / 2
    top = looks[private].position[1] - size(private)[1] / 2
    pitch = perspective.arrangement.spacing["y"]
    assert 18 <= top - bottom <= pitch  # one normal spacing at most, not several empty rows
    facts = resolve(chosen, graph, size=drawn(graph)).nodes  # as the data placed it, by far
    assert facts[private].position[1] - facts["entry"].position[1] > (
        looks[private].position[1] - looks["entry"].position[1]
    )


def test_reflow_by_default_only_with_a_unit_axis():
    unit = parse({"name": "u", "arrangement": {"y": {"measure": "row", "unit": 1}}})
    scaled = parse({"name": "s", "arrangement": {"y": {"measure": "row"}}})
    off = parse({"name": "o", "arrangement": {"y": {"measure": "row", "unit": 1}, "room": False}})
    assert unit.arrangement.reflows and not scaled.arrangement.reflows
    assert not off.arrangement.reflows
    g = Graph()
    for i, row in (("a", 0), ("b", 1), ("c", 7)):
        g.add_node(Node(i, "Step", i, {"row": row}))
    y = {i: k.position[1] for i, k in resolve(unit, g).nodes.items()}
    pitch = unit.arrangement.spacing["y"]
    assert y["c"] - y["b"] == pytest.approx(pitch)  # the six empty rows closed
    y = {i: k.position[1] for i, k in resolve(off, g).nodes.items()}
    assert y["c"] - y["b"] == pytest.approx(6 * pitch)


def test_follow_changes_and_the_camera_in_the_situation(graph, perspective):
    live = LiveGraph(graph)
    live.look_from(perspective.choose("check-then-do"))
    assert live.situation.follows
    live.take_camera()
    assert live.situation.camera_taken and not live.situation.follows
    live.look_from(perspective.choose("main-path"))  # a new look keeps who has the camera
    assert live.situation.camera_taken
    live.take_camera(False)  # an explicit fit gives it back
    assert live.situation.follows
    chosen = perspective.choose("check-then-do")
    live = LiveGraph(composed(graph, chosen.composing).graph)
    live.look_from(chosen)
    size = drawn(live.graph)
    on = live.looks(size).nodes["body-8"].position
    live.set_follow(False)
    assert not live.situation.follows
    off = live.looks(size).nodes["body-8"].position
    assert off[1] > on[1]  # without reflow, the data's empty rows stay


@pytest.mark.parametrize("name", ["as-written", "check-then-do"])
def test_a_step_leaves_at_its_bottom_and_what_follows_stands_below(graph, perspective, name):
    chosen = perspective.choose(name)
    shown = composed(graph, chosen.composing).graph
    size = drawn(shown)
    looks = resolve(chosen, shown, size=size).nodes
    step, then = looks["body-9-body-0"], looks["body-10"]  # ensure_gitignore(), then the diamond
    assert (step.entry, step.exit) == ("top", "bottom")
    assert (looks["body-8"].entry, looks["body-8"].exit) == ("top", "facing")  # a decision
    bottom = step.position[1] + size("body-9-body-0")[1] / 2
    top = then.position[1] - size("body-10")[1] / 2
    assert top >= bottom + 18  # the path reads downward: no hook back up
    assert step.position[1] > looks["body-8"].position[1]  # below the diamond it leaves
