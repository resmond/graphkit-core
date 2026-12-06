"""Perspectives (D25, step 3): arrangement (axes, relation planes) and the camera."""

import itertools

import pytest

from graphkit_core.model import Edge, Graph, Node, ranks
from graphkit_core.perspective import (
    VIEWPOINTS,
    VOCABULARY,
    Arrangement,
    Axis,
    Camera,
    PerspectiveError,
    arrange,
    parse,
    project,
    resolve,
)


@pytest.fixture
def graph():
    """a calls b calls c; a and d use type T; files in two modules."""
    g = Graph()
    files = {"a": "src/App/A.cpp", "b": "src/App/B.cpp", "c": "src/Gui/C.cpp", "d": "src/App/D.cpp"}
    for n, f in files.items():
        g.add_node(Node(n, "Function", n, {"file": f, "lines": ord(n) - 96}))
    g.add_node(Node("T", "Class", "T", {"file": "src/App/T.h"}))
    g.add_edge(Edge("c1", "CALLS", "a", "b"))
    g.add_edge(Edge("c2", "CALLS", "b", "c"))
    g.add_edge(Edge("u1", "USES_TYPE", "a", "T"))
    g.add_edge(Edge("u2", "USES_TYPE", "d", "T"))
    return g


TEST_BED = {
    "name": "type-use-and-calls",
    "params": {"target": "a"},
    "interest": {"focus": "{target}", "follow": ["CALLS", "USES_TYPE"]},
    "arrangement": {
        "x": {"rank": "USES_TYPE"},
        "y": {"band": "file", "segments": 2},
        "z": {"rank": "CALLS"},
    },
    "camera": {"viewpoint": "face-xy", "target": "focus"},
}


def test_ranks_follow_edges_and_break_cycles():
    assert ranks("abcd", [("a", "b"), ("b", "c"), ("c", "a")]) == {"a": 0, "b": 1, "c": 2, "d": 0}


def test_axis_coordinates(graph):
    pos = arrange(Arrangement({"x": Axis("rank", ("CALLS",))}), graph)
    step = 260.0
    assert [pos[n][0] for n in "abc"] == [0, step, 2 * step]
    rev = arrange(Arrangement({"x": Axis("rank", ("CALLS",), reverse=True)}), graph)
    assert rev["c"][0] == 0 and rev["a"][0] == 2 * step
    measured = arrange(Arrangement({"x": Axis("measure", "lines", steps=3)}), graph)
    assert measured["a"][0] == 0 and measured["d"][0] == 3 * step and measured["T"][0] == 0


def test_bands_and_spread_never_overlap_face_on(graph):
    p = parse(TEST_BED).bind()
    pos = arrange(p.arrangement, graph)
    # bands: src/App (a, b, d, T) above src/Gui (c)
    assert max(pos[n][1] for n in "abdT") < pos["c"][1]
    # no two nodes at one place on either relation plane through y
    for plane in ((0, 1), (2, 1)):
        spots = [tuple(pos[n][k] for k in plane) for n in pos]
        assert len(set(spots)) == len(spots), plane


def test_resolve_places_nodes_and_aims_the_camera(graph):
    looks = resolve(parse(TEST_BED).bind(target="b"), graph)
    assert looks.arranged and looks.camera.viewpoint == "face-xy"
    assert looks.target == looks.nodes["b"].position  # orbits the focus
    assert looks.nodes["b"].position[1] == 0.0  # the focus takes the first slot of its band
    assert set(looks.planes) == {"xy", "xz", "yz"}
    assert looks.planes["yz"] == "band file / rank CALLS"
    plain = resolve(parse({"name": "p"}), graph)
    assert not plain.arranged and plain.nodes["a"].position is None


def test_face_on_views_show_the_axes():
    target = (100.0, 50.0, 30.0)
    pos = (300.0, 80.0, 500.0)
    front = project(pos, Camera.at("face-xy"), target)
    assert (round(front.x), round(front.y), front.scale) == (300, 80, 1.0)  # world x, y
    side = project(pos, Camera.at("face-zy"), target)
    assert (round(side.x), round(side.y)) == (100 + 470, 80)  # z across, about the target
    top = project(pos, Camera.at("face-xz"), target)
    assert (round(top.x), round(top.y)) == (300, 50 + 470)  # z down


def test_perspective_projection_shrinks_the_far():
    cam = Camera(projection="perspective", distance=1000)
    near, far = project((100, 0, -500), cam), project((100, 0, 1000), cam)
    assert near.scale == 2.0 and far.scale == 0.5
    assert near.x == 200 and far.x == 50 and far.depth > near.depth


def test_pivot_and_glide():
    cam = Camera.at("face-xy").pivot(yaw=90)
    assert cam.viewpoint == "face-zy"
    assert Camera(yaw=350).pivot(yaw=20).yaw == pytest.approx(10)
    assert Camera(pitch=80).pivot(pitch=30).pitch == 90  # pitch stops at the top
    half = Camera(yaw=350).toward(Camera(yaw=10), 0.5)  # the short way round
    assert half.yaw == pytest.approx(0) or half.yaw == pytest.approx(360)
    assert set(VIEWPOINTS) >= {"face-xy", "face-zy", "face-xz"}


@pytest.mark.parametrize(
    "data, where",
    [
        ({"arrangement": {}}, "binds no axis"),
        ({"arrangement": {"w": {"rank": "C"}}}, "arrangement.w: unknown"),
        ({"arrangement": {"x": {"rank": "C", "band": "f"}}}, "exactly one of"),
        ({"arrangement": {"x": {"band": "f", "reverse": True}}}, "x.reverse: unknown for band"),
        ({"arrangement": {"x": {"band": "f", "segments": 0}}}, "segments: a whole number"),
        ({"arrangement": {"x": {"rank": "C"}, "spread": "w"}}, "spread: one of"),
        ({"arrangement": {"x": {"rank": "C"}, "spacing": {"x": 0}}}, "spacing.x: a number"),
        ({"camera": {"viewpoint": "below"}}, "camera.viewpoint: one of"),
        ({"camera": {"viewpoint": "face-xy", "yaw": 3}}, "not both"),
        ({"camera": {"pitch": 120}}, "camera.pitch: a number"),
        ({"camera": {"projection": "fisheye"}}, "camera.projection"),
        ({"camera": {"zoom": 2}}, "camera.zoom: unknown"),
    ],
)
def test_errors_say_where(data, where):
    with pytest.raises(PerspectiveError, match=where):
        parse({"name": "x", **data})


def test_bind_fills_arrangement_and_camera():
    p = parse(
        {
            "name": "x",
            "params": {"family": "CALLS", "at": "a"},
            "arrangement": {"x": {"rank": "{family}"}, "y": {"band": "{family}"}},
            "camera": {"target": "{at}"},
        }
    ).bind(family="INHERITS", at="q")
    assert p.arrangement.axes["x"].of == ("INHERITS",) and p.arrangement.axes["y"].of == "INHERITS"
    assert p.camera.target == ("q",)


def test_vocabulary_explains_arrangement_and_camera():
    assert "x, y, z" in VOCABULARY["arrangement"] and "viewpoint" in VOCABULARY["camera"]
    assert "camera" not in VOCABULARY["not_yet"]


def test_slots_stay_few_on_a_grid():
    """Nine nodes on a 3 x 3 grid of x and z in one band: three slots suffice."""
    g = Graph()
    for i, j in itertools.product(range(3), range(3)):
        g.add_node(Node(f"n{i}{j}", "F", "n", {"i": i, "j": j}))
    arr = Arrangement({"x": Axis("band", "i"), "z": Axis("band", "j")})
    ys = {p[1] for p in arrange(arr, g).values()}
    assert len(ys) <= 5  # greedy: at most 2 * 3 - 1


def test_slots_wrap_into_columns_without_overlap():
    """Thirty nodes in one band, all at x = 0, along z in three steps: wrapped after 4 rows."""
    g = Graph()
    for n in range(30):
        g.add_node(Node(f"n{n}", "F", "n", {"m": "same", "k": n % 3}))
    arr = Arrangement({"y": Axis("band", "m"), "z": Axis("band", "k")}, rows=4)
    pos = arrange(arr, g)
    assert len({p[1] for p in pos.values()}) == 4  # never more than four rows
    spots = [(p[2], p[1]) for p in pos.values()]  # z-y: the one relation plane
    assert len(set(spots)) == len(spots)
    lone = arrange(Arrangement({"x": Axis("band", "m")}, spread="x", rows=4), g)
    assert len(set(lone.values())) == 30  # spread x, nothing else bound: columns go along y


def test_labels_name_axes_bands_and_steps(graph):
    looks = resolve(parse(TEST_BED).bind(), graph)
    labels = {(lb.axis, lb.kind, lb.text): lb.position for lb in looks.labels}
    assert ("y", "title", "y: band file") in labels and ("z", "title", "z: rank CALLS") in labels
    app, gui = labels[("y", "step", "src/App")], labels[("y", "step", "src/Gui")]
    assert app[1] < gui[1] == looks.nodes["c"].position[1]  # a band's name at its first row
    assert app[0] < min(lk.position[0] for lk in looks.nodes.values())  # beside the nodes
    steps = sorted(p[2] for (a, k, _), p in labels.items() if a == "z" and k == "step")
    assert steps == [0.0, 260.0, 520.0]  # one per rank along CALLS
    assert labels[("z", "step", "CALLS 1")][1] < 0  # above the nodes


def test_edges_fade_as_they_point_at_the_viewer():
    from graphkit_core.perspective import end_on_opacity, foreshortening

    a, b = (0.0, 0.0, 0.0), (0.0, 0.0, 300.0)  # along z
    assert foreshortening(a, b, Camera.at("face-xy")) == pytest.approx(0.0, abs=1e-9)
    assert foreshortening(a, b, Camera.at("face-zy")) == pytest.approx(1.0)
    assert foreshortening(a, a, Camera()) == 1.0
    assert end_on_opacity(0.0) == pytest.approx(0.15) and end_on_opacity(1.0) == 1.0
    assert parse({"name": "x", "camera": {"fade_end_on": False}}).camera.fade_end_on is False
