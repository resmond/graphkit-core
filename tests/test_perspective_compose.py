"""Composed layouts (D30): a focus posed on one face with its ports by category, and nests of
containers within containers."""

import pytest

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective import PerspectiveError, parse, resolve, to_dict
from graphkit_core.perspective.compose import Nest, Pose, nest_layout, pose_layout


def uses() -> Graph:
    """Gui uses five things through three ports; 'loose' is not connected."""
    g = Graph()
    for i in ["Gui", "QWidget", "QThread", "QTimer", "SoNode", "malloc", "loose"]:
        g.add_node(Node(i, "N", i))
    for i, (target, port, n) in enumerate(
        [
            ("QWidget", "UI", 50),
            ("QThread", "Threading", 9),
            ("QTimer", "Threading", 20),
            ("SoNode", "Scene", 30),
            ("QTimer", "UI", 2),  # QTimer is used under two ports: it stands under its heavier
            ("malloc", None, 1),  # no port: the default out port
        ]
    ):
        g.add_edge(Edge(f"e{i}", "USES", "Gui", target, {"n": n}, source_port=port))
    return g


def test_a_focus_on_top_with_what_it_uses_below_each_port():
    c = pose_layout(Pose("Gui", "top", spacing={"x": 100, "y": 50}, gap=200), uses())
    assert c.direction == "vertical"
    assert c.ports["Gui"] == ("UI", "Threading", "Scene", "out")  # the edges' order
    assert c.positions["Gui"] == (0.0, 0.0, 0.0)
    width = c.sizes["Gui"][0]
    xs = {i: c.positions[i][0] for i in ("QWidget", "QTimer", "SoNode", "malloc")}
    assert xs["QWidget"] < xs["QTimer"] < xs["SoNode"] < xs["malloc"]  # in port order
    assert -width / 2 < xs["QWidget"] and xs["malloc"] < width / 2  # under the focus
    # the heavier first, nearest the focus; a second row further down
    assert c.positions["QTimer"][1] == 200 and c.positions["QThread"][1] == 250
    assert c.positions["loose"][0] > width / 2  # after the last slot


def test_a_focus_at_the_bottom_or_sideways():
    bottom = pose_layout(Pose("Gui", "bottom", gap=200), uses())
    assert bottom.positions["QWidget"][1] == -200  # above
    left = pose_layout(Pose("Gui", "left", gap=200), uses())
    assert left.direction == "horizontal" and left.sizes["Gui"][0] is None
    assert left.positions["QWidget"][0] == 200 and left.sizes["Gui"][1] > 0
    ys = [left.positions[i][1] for i in ("QWidget", "QTimer", "SoNode")]
    assert ys == sorted(ys)  # down the side in port order
    right = pose_layout(Pose("Gui", "right", gap=200), uses())
    assert right.positions["QWidget"][0] == -200


def test_drawn_sizes_keep_the_nodes_apart():
    drawn = {"Gui": (0.0, 70.0), "QThread": (300.0, 40.0)}  # the rest are 100 x 40

    def size(i):
        return drawn.get(i, (100.0, 40.0))

    pose = Pose("Gui", "top", spacing={"x": 100, "y": 50}, gap=200)
    c = pose_layout(pose, uses(), size=size)
    # rows: the tallest node plus clear (60) apart; the gap was already enough
    assert c.positions["QTimer"][1] == 200 and c.positions["QThread"][1] == 300
    # side by side: the widest node in a slot plus clear (80), edge to edge
    x = {i: c.positions[i][0] for i in ("QWidget", "QThread", "SoNode")}
    assert x["QThread"] - x["QWidget"] - (150 + 50) >= 80
    assert x["SoNode"] - x["QThread"] - (150 + 50) >= 80
    tight = pose_layout(Pose("Gui", "top", gap=20, clear={"x": 0, "y": 10}), uses(), size=size)
    assert tight.positions["QWidget"][1] == 35 + 20 + 10  # the first row clears the focus


def layered() -> Graph:
    g = Graph()
    for i, layer in [("App", "1 App"), ("Gui", "2 Core"), ("Base", "2 Core"), ("Qt", None)]:
        g.add_node(Node(i, "N", i, {"layer": layer} if layer else {}))
    return g


def test_virtual_containers_by_a_property():
    c = nest_layout(Nest(by=("layer",), spacing={"x": 100, "y": 50}, pad=10), layered())
    titles = [b.title for b in c.boxes]
    assert titles == ["1 App", "2 Core"] and all(b.node is None for b in c.boxes)
    core = c.boxes[1]
    for i in ("Gui", "Base"):
        x, y, _ = c.positions[i]
        assert core.x0 < x < core.x1 and core.y0 < y < core.y1
    assert c.boxes[0].y1 < core.y0  # the outer level is a column: boxes one above another
    assert c.positions["Gui"][1] == c.positions["Base"][1]  # inside, a row
    assert not any(
        b.x0 < c.positions["Qt"][0] < b.x1 and b.y0 < c.positions["Qt"][1] < b.y1 for b in c.boxes
    )  # no layer: in no box


def test_real_containers_within_containers():
    g = Graph()
    for i in ["Gui", "Inventor", "Quarter", "SoFCDB", "SoFCSelection", "QuarterWidget"]:
        g.add_node(Node(i, "N", i))
    for a, b in [
        ("Gui", "Inventor"),
        ("Gui", "Quarter"),
        ("Inventor", "SoFCDB"),
        ("Inventor", "SoFCSelection"),
        ("Quarter", "QuarterWidget"),
    ]:
        g.add_edge(Edge(f"{a}>{b}", "CONTAINS", a, b))
    g.add_edge(Edge("loop", "CONTAINS", "SoFCDB", "Gui"))  # a cycle is broken, not followed
    c = nest_layout(Nest(contains=("CONTAINS",)), g)
    boxes = {b.node: b for b in c.boxes}
    assert set(boxes) == {"Gui", "Inventor", "Quarter"}
    assert boxes["Gui"].depth == 0 and boxes["Inventor"].depth == 1
    inv, gui = boxes["Inventor"], boxes["Gui"]
    assert gui.x0 < inv.x0 and inv.x1 < gui.x1 and gui.y0 < inv.y0 and inv.y1 < gui.y1
    x, y, _ = c.positions["SoFCDB"]
    assert inv.x0 < x < inv.x1 and inv.y0 < y < inv.y1
    x, y, _ = c.positions["Inventor"]  # the container's node heads its box
    assert inv.x0 < x < inv.x1 and y < c.positions["SoFCDB"][1]


def test_a_perspective_with_a_pose_parses_binds_resolves_and_writes_back():
    raw = {
        "name": "uses",
        "params": {"focus": "Gui"},
        "pose": {"focus": "{focus}", "face": "top", "stack": 4},
        "rules": [{"match": {"type": "N"}, "form": "name"}],
    }
    p = parse(raw)
    assert parse(to_dict(p)) == p
    bound = p.bind(focus=["Gui"])  # a list, as a node's mutation gives it: the first
    assert bound.pose.focus == "Gui"
    looks = resolve(bound, uses())
    assert looks.arranged and looks.direction == "vertical"
    gui = looks.nodes["Gui"]
    assert gui.width and gui.ports[0] == "UI" and gui.position == (0.0, 0.0, 0.0)
    assert looks.focus == ("Gui",)
    nest = resolve(parse({"name": "n", "nest": {"by": "layer"}}), layered())
    assert [b.title for b in nest.boxes] == ["1 App", "2 Core"]


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"pose": {"focus": "a"}, "nest": {"by": "x"}}, "one of arrangement, pose or nest"),
        ({"pose": {"focus": "a", "face": "up"}}, "pose.face"),
        ({"pose": {"face": "top"}}, "pose.focus"),
        ({"nest": {}}, "by .*or contains"),
        ({"nest": {"by": "x", "direction": ["diagonal"]}}, "nest.direction"),
        ({"pose": {"focus": "a", "colour": 1}}, "unknown"),
    ],
)
def test_bad_poses_and_nests(raw, message):
    with pytest.raises(PerspectiveError, match=message):
        parse({"name": "p", **raw})


def test_a_port_no_node_stands_under_keeps_its_slot():
    g = uses()
    g.add_edge(Edge("x", "USES", "Gui", "QWidget", {"n": 1}, source_port="Memory"))
    c = pose_layout(Pose("Gui", "top", spacing={"x": 100, "y": 50}), g)
    assert c.ports["Gui"] == ("UI", "Threading", "Scene", "out", "Memory")


def test_a_slot_is_as_wide_as_its_lines_and_its_port_stands_at_its_centre():
    c = pose_layout(Pose("Gui", "top", spacing={"x": 100, "y": 50}, stack=1), uses())
    at, size = c.port_at["Gui"], c.sizes["Gui"][0]
    assert list(at) == sorted(at) and 0 < at[0] and at[-1] < 1
    threading = c.ports["Gui"].index("Threading")
    port_x = at[threading] * size - size / 2  # the focus is centred on x = 0
    xs = [c.positions[i][0] for i in ("QThread", "QTimer")]
    assert xs[0] != xs[1] and abs(sum(xs) / 2 - port_x) < 1e-6  # two lines, either side
