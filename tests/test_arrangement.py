"""Arrangements (D70): one set of places, melds, moves carried back, own lines, steps, the switch
for planes in space, the stack's camera and the tools. The checks the drafts taught
(stack-and-meld's check.py, layers-in-space's check_window.py) are here as rules, no window."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from graphkit_core.arrangement import (
    FLAT,
    MELD,
    MODEL,
    SLIDE,
    STACK,
    STACKED,
    TURN,
    WOVEN,
    Arranger,
    Layered,
    LayeredError,
    Places,
    PlaneLine,
    StackCamera,
    WayBack,
    available,
    capped,
    own_lines,
    step_kind,
)
from graphkit_core.arrangement.camera import invert
from graphkit_core.arrangement.tools import arrangement_tools
from graphkit_core.settings.store import Settings
from graphkit_core.tools import run_handler

CHAIN = Path(__file__).parent / "fixtures" / "arrangement-chain.json"
QUERY, SCHEMA, LINEAGE = 2, 1, 0  # depths in the chain (presentation 4 at the top)


SMALL = [("a", "down"), ("b", "down"), ("c", "down"), ("u", "up"), ("w", "up")]


@pytest.fixture
def chain() -> Layered:
    return Layered.load(CHAIN)


def test_the_chain_has_five_layers_top_down(chain):
    assert chain.layers == ("presentation", "return type", "query", "schema", "lineage")
    assert chain.depth("lineage") == 0 and chain.layer_at(4) == "presentation"
    assert len(chain.ids(QUERY)) == 3 and len(chain.ids(LINEAGE)) == 27
    assert Layered.from_mapping(chain.to_mapping()).to_mapping() == chain.to_mapping()


def test_a_broken_layered_graph_is_refused():
    with pytest.raises(LayeredError):
        Layered.from_mapping({"layers": ["a"], "elements": [{"id": "x", "layer": "b"}]})
    with pytest.raises(LayeredError):
        Layered.from_mapping({"layers": ["a"], "elements": [], "links": [["x", "y", ""]]})


def test_each_element_stands_over_what_it_is_derived_from(chain):
    p = Places(chain)
    small = Places(
        Layered.from_mapping(
            {
                "layers": ["up", "down"],
                "elements": [{"id": i, "layer": lay} for i, lay in SMALL],
                "links": [["u", "a", ""], ["u", "c", ""], ["w", "c", ""]],
            }
        )
    )
    a, c = small.centre["a"][0], small.centre["c"][0]
    assert small.centre["u"][0] == pytest.approx((a + c) / 2)  # over the mean of its sources
    assert small.centre["w"][0] >= c  # over c, or pushed right by u only
    for k in range(len(chain.layers)):
        ys = {p.centre[i][1] for i in chain.ids(k)}
        assert min(ys) >= p.sizes.margin  # every layer starts at the top of its own plane
    xs = [x for x, _ in p.centre.values()]
    assert min(xs) == pytest.approx(p.sizes.box_w / 2 + p.sizes.margin)
    assert p.wide > 0 and p.high > 0


def test_rows_fold_after_seven(chain):
    p = Places(chain)
    rows = {p.centre[i][1] for i in chain.ids(LINEAGE)}
    assert len(rows) == 4  # 27 elements: rows of 7, 7, 7, 6


def test_a_flat_view_opens_with_the_stack_places(chain):
    p = Places(chain)
    flat = p.flat([QUERY])
    assert flat == {i: p.centre[i] for i in chain.ids(QUERY)}
    stacked = p.flat([QUERY, SCHEMA], STACKED)
    for i in chain.ids(QUERY):  # the upper layer keeps its places
        assert stacked[i] == p.centre[i]
    for i in chain.ids(SCHEMA):  # the lower one goes below it, each keeping its x
        assert stacked[i][0] == p.centre[i][0]
        assert stacked[i][1] > max(stacked[j][1] for j in chain.ids(QUERY))


def test_woven_puts_each_variable_above_what_it_names(chain):
    p = Places(chain)
    woven = p.flat([QUERY, SCHEMA], WOVEN)
    for i in chain.ids(QUERY):
        under = [b for b, _ in chain.derived_from(i) if chain.depth_of(b) == SCHEMA]
        assert under
        assert woven[i][1] < min(woven[b][1] for b in under)
    xs = sorted(woven[i][0] for i in chain.ids(QUERY) if woven[i][1] == woven["var:k"][1])
    assert all(b - a >= p.sizes.step_x for a, b in zip(xs, xs[1:], strict=False))  # no overlap
    with pytest.raises(ValueError):
        p.flat([QUERY, SCHEMA], "braided")
    with pytest.raises(ValueError):
        p.flat([0, 1, 2])


def test_a_move_carries_back_to_every_arrangement(chain):
    """stack-and-meld's check: a node moved by (150, 40) in a flat view stands moved by the same
    on its plane, and in every other flat view afterwards."""
    p = Places(chain)
    node = chain.ids(QUERY)[0]
    before = p.centre[node]
    flat = p.flat([QUERY])
    moved = p.take_back([QUERY], {node: (flat[node][0] + 150, flat[node][1] + 40)})
    assert moved == {node: (150, 40)}
    assert p.centre[node] == (before[0] + 150, before[1] + 40)
    assert p.flat([QUERY, SCHEMA], STACKED)[node] == p.centre[node]
    woven_before = Places(chain).flat([QUERY, SCHEMA], WOVEN)
    moved_meld = p.take_back(
        [QUERY, SCHEMA], {node: p.flat([QUERY, SCHEMA], STACKED)[node]}, STACKED
    )
    assert moved_meld == {}  # put where it already stands: no move
    assert woven_before  # the woven meld still lays out


def test_own_lines_go_through_every_layer(chain):
    lit = own_lines(chain, "var:c")
    # down: what c names and is reached by, and their lineage; up: the roles that come of c
    assert {"label:Function", "step:Function-CALLS->Function", "kind:code:calls"} <= lit.elements
    assert "role:c" in lit.elements
    assert "var:k" not in lit.elements
    assert all(k.derived in lit.elements and k.source in lit.elements for k in lit.links)
    assert len(lit.links) < len(chain.links)


def test_what_is_not_shown_is_counted():
    c = capped(["a", "b", "c", "d", "e"], 3, first=["d"])
    assert c.shown == ("d", "a", "b") and c.more == 2 and c.says == "+2 more"
    assert capped(["a"], 3).says == ""
    with pytest.raises(ValueError):
        capped(["a"], -1)


def test_the_kind_of_step_decides_the_move():
    kinds = {"a": "class", "b": "class", "c": "function"}
    assert step_kind("class", "class") == SLIDE and step_kind("class", "function") == TURN
    way = WayBack(kinds.__getitem__)
    assert way.go("a") is None
    assert way.go("b").move == SLIDE
    assert way.go("c").move == TURN
    assert way.previous == "b"  # kept marked in view
    step = way.back()
    assert (step.before, step.after, step.move) == ("c", "b", TURN)
    way.go("c")
    assert way.go("a").after == "a" and way.path == ["a"]  # back where one began: cut there


def test_stack_is_offered_only_when_switched_on_with_a_painter():
    assert available(True, True) == (FLAT, MELD, STACK)
    assert STACK not in available(False, True)
    assert STACK not in available(True, False)


def test_asking_for_a_stack_that_is_off_shows_flat_with_the_reason(chain):
    a = Arranger(chain, space_on=False)
    assert a.shown.kind == FLAT and a.shown.depths == (QUERY,)
    asked = a.ask(STACK, by=MODEL)
    assert asked.shown.kind == FLAT and "switched off" in asked.reason
    assert a.log[-1].by == MODEL
    b = Arranger(chain, painter_present=False)
    assert "no painter" in b.ask(STACK).reason


def test_switching_space_off_while_a_stack_is_shown(chain):
    a = Arranger(chain)
    assert a.shown.kind == STACK and a.shown.depths == (0, 1, 2, 3, 4)
    entry = a.set_space(on=False)
    assert entry is not None and a.shown.kind == FLAT
    assert a.set_space(on=True) is None  # nothing shown changes by itself


def test_ask_normalises_layers(chain):
    a = Arranger(chain)
    assert a.ask(MELD).shown.depths == (SCHEMA, QUERY)  # query over schema by default
    assert a.ask(MELD, ["query"]).shown.depths == (SCHEMA, QUERY)
    assert a.ask(MELD, ["lineage"]).shown.depths == (0, 1)
    assert a.ask(FLAT, ["schema"]).shown.depths == (SCHEMA,)
    assert a.ask(MELD, ["query", "schema"], WOVEN).shown.style == WOVEN
    assert a.flat_places() == a.places.flat((SCHEMA, QUERY), WOVEN)
    with pytest.raises(ValueError):
        a.ask("spiral")
    with pytest.raises(ValueError):
        a.ask(FLAT, ["nowhere"])


def test_moves_from_the_arranger(chain):
    a = Arranger(chain)
    with pytest.raises(ValueError):
        a.moved({})
    a.ask(FLAT, ["query"])
    places = a.flat_places()
    x, y = places["var:m"]
    assert a.moved({"var:m": (x + 10, y)}) == {"var:m": (10, 0)}


def test_choose_lights_own_lines_and_keeps_the_way(chain):
    a = Arranger(chain)
    assert a.choose("var:k") is None
    step = a.choose("label:Class")
    assert step.move == TURN  # another layer
    assert a.lit().node == "label:Class"
    a.choose(None)
    assert a.lit() is None
    with pytest.raises(ValueError):
        a.choose("nothing")


def test_the_switch_is_a_setting():
    assert Settings().arrangements_space is True
    off = Settings.from_mapping({"arrangements_space": False})
    assert off.arrangements_space is False
    assert off.to_mapping()["arrangements_space"] is False
    assert "arrangements_space" not in Settings().to_mapping()


# ---- the stack's camera: picking with no window ----------------------------------------------
RECT = (-20.0, -20.0, 1200.0, 500.0)
W, H = 1200.0, 800.0


def test_seen_and_under_agree():
    cam = StackCamera(target=2.0)
    for depth, x, y in [(0, 100, 100), (2, 600, 230), (4, 1100, 400)]:
        at = cam.seen(depth, x, y, RECT, W, H)
        assert at is not None
        back = cam.under(*at, depth, RECT, W, H)
        assert back == pytest.approx((x, y), abs=1e-6)


def test_hits_put_the_nearest_plane_first_and_empty_space_lets_through():
    """layers-in-space's check: a click on a plane reaches what is under it; outside a plane's
    edges the click goes on to the plane behind."""
    cam = StackCamera(yaw=0, pitch=0, near=3000, gap=300, target=2.0)
    hits = cam.hits(W / 2, H / 2, [True] * 5, RECT, W, H)
    assert [k for k, _, _ in hits] == [4, 3, 2, 1, 0]  # looking straight down the stack
    assert cam.hits(W / 2, H / 2, [True, True, False, False, False], RECT, W, H)[0][0] == 1
    tilted = StackCamera(yaw=-32, pitch=20, near=4000, gap=520, target=2.0)
    edge = tilted.seen(4, RECT[0] + RECT[2] + 60, 200, RECT, W, H)  # beside the nearest plane
    assert edge is not None
    assert all(k != 4 for k, _, _ in tilted.hits(*edge, [True] * 5, RECT, W, H))


def test_camera_moves_and_order():
    cam = StackCamera()
    assert cam.turned(10, 200).pitch == 89.0
    assert cam.nearer(0.0001).near == 250.0
    half = cam.towards(StackCamera(yaw=0, pitch=0), 0.5)
    assert half.yaw == pytest.approx(-16.0)
    order = StackCamera(yaw=0, pitch=0, target=2.0).order(5, W, H)
    assert order[0] == 0 and order[-1] == 4  # the eye is above the top plane
    assert cam.face(RECT, W, H) > 0
    assert invert(((0,) * 4,) * 4) is None


def test_a_plane_line_gives_the_painter_eleven_numbers():
    assert len(PlaneLine(0, 1, 2, 1, 3, 4).row()) == 11


# ---- the tools ---------------------------------------------------------------------------------
class Host:
    def __init__(self, layered: Layered, space_on: bool = True) -> None:
        self.arranger = Arranger(layered, space_on=space_on)
        self.drawn = 0

    def arrange(self, kind, layers=(), style=None, by=""):
        self.drawn += 1
        return self.arranger.ask(kind, layers, style, by=by or "person")

    def choose(self, element):
        self.arranger.choose(element)


def _tool(specs, name):
    return next(s for s in specs if s.name == name)


def _run(spec, args):
    out = run_handler(spec, args)
    assert not out.is_error, out.content
    return json.loads(out.content)


def test_tools_describe_and_change_the_arrangement(chain):
    host = Host(chain, space_on=False)
    specs = arrangement_tools(host)
    assert {s.group for s in specs} == {"arrangement"}
    out = _run(_tool(specs, "describe_arrangement"), {})
    assert STACK not in out["available"]
    out = _run(_tool(specs, "set_arrangement"), {"arrangement": "stack"})
    assert out["arrangement"] == FLAT and "switched off" in out["reason"]
    assert host.arranger.log[-1].by == MODEL and host.drawn == 1
    out = _run(
        _tool(specs, "set_arrangement"),
        {"arrangement": "meld", "layers": ["query", "schema"], "style": "woven"},
    )
    assert out["style"] == "woven" and out["layers"] == ["query", "schema"]
    out = _run(_tool(specs, "choose_element"), {"element": "var:c"})
    assert out["chosen"] == "var:c" and out["own_lines"] > 0
