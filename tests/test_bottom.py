"""Where the systemic controls stand along the bottom of the window (qt-graphkit D72)."""

import pytest

from graphkit_core.mwidget import SpecError
from graphkit_core.mwidget.bottom import GAP, Order, Piece, arrange, load_order

ROOM = (10, 30, 1000, 600)  # its bottom: 630
ORDER = Order(left=("view", "messages"), centre=("ask",), right=("notes", "talk"))


def label(name, w=100, h=20, **more):
    return Piece(name, w, h, **more)


def body(name, w=300, h=200, **more):
    return Piece(name, w, h, open=True, **more)


def apart(boxes):
    boxes = list(boxes)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            aside = a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
            assert aside or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1], (a, b)


def test_the_order_is_read_from_a_file(tmp_path):
    path = tmp_path / "bottom.yaml"
    path.write_text("left: [view, messages]\ncentre:\nright: [talk]\n")
    order = load_order(path)
    assert order == Order(("view", "messages"), (), ("talk",))
    assert order.zone("talk") == "right" and order.zone("other") is None
    path.write_text("")
    assert load_order(path) == Order()


@pytest.mark.parametrize(
    "data, says",
    [
        ({"top": ["view"]}, "no zone top"),
        ({"left": ["view"], "right": ["view"]}, "view named twice"),
        ({"left": "view"}, "a list"),
        ({"left": [1]}, "a list"),
        (["view"], "a list"),
    ],
)
def test_a_wrong_order_says_what_is_wrong(data, says):
    with pytest.raises(SpecError, match=says):
        Order.read(data)


def test_labels_rest_side_by_side_on_one_line_each_zone_from_its_side():
    names = ("talk", "messages", "ask", "view", "notes")
    at = arrange(ORDER, ROOM, [label(n) for n in names])
    assert {b[1] + b[3] for b in at.values()} == {630}
    assert [at[n, False][0] for n in ("view", "messages", "ask", "notes", "talk")] == [
        10,
        10 + 100 + GAP,
        460,
        910 - 100 - GAP,
        910,
    ]


def test_a_piece_not_listed_or_not_shown_has_no_place():
    at = arrange(ORDER, ROOM, [label("other"), label("view", shown=False), label("messages")])
    assert at == {("messages", False): (10, 610, 100, 20)}


def test_a_full_row_goes_on_above():
    at = arrange(ORDER, ROOM, [label("view", 600), label("messages", 600)])
    assert at["messages", False] == (10, 610 - GAP - 20, 600, 20)


def test_an_open_body_stands_above_the_labels_under_it():
    at = arrange(ORDER, ROOM, [label("view"), label("messages", h=40), body("view")])
    assert at["view", False] == (10, 610, 100, 20)  # its label stays where it was
    assert at["view", True] == (10, 590 - GAP - 200, 300, 200)


def test_a_body_stands_over_its_label_and_in_the_right_zone_at_the_right_edge():
    at = arrange(ORDER, ROOM, [body("talk", label=(400, 100))])
    assert at["talk", True] == (710, 430, 300, 200)  # the right zone: wherever its label is
    at = arrange(ORDER, ROOM, [body("view", label=(400, 100))])
    assert at["view", True] == (400, 430, 300, 200)  # the left zone: left edges
    at = arrange(ORDER, ROOM, [body("view", label=(900, 100))])
    assert at["view", True] == (710, 430, 300, 200)  # inside the room


def test_open_bodies_do_not_cover_each_other():
    parts = [body("notes", 400, label=(300, 80)), body("talk", 500, label=(400, 80))]
    at = arrange(ORDER, ROOM, parts)
    apart(at.values())
    assert at["talk", True][0] == 510  # the last of the zone has the edge
    assert at["notes", True][:2] == (510 - GAP - 400, 430)  # set beside it
    parts = [body("view", 600), body("talk", 600)]
    at = arrange(ORDER, ROOM, parts)
    apart(at.values())
    assert at["talk", True][1] == 430 - GAP - 200  # no room beside it: above


def test_with_no_free_place_a_body_stands_at_its_own_inside_the_room():
    at = arrange(ORDER, ROOM, [body("view", 900, 500), body("talk", 900, 500)])
    assert at["talk", True] == (110, 130, 900, 500)
    huge = arrange(ORDER, ROOM, [label("view"), body("view", 2000, 900)])
    assert huge["view", True][:2] == (10, 30)


def test_the_line_is_as_high_as_a_near_room_needs_shown_or_not():
    graph = (24, 60, 900, 556)  # its bottom: 616, 14 above the window's
    for shown in (True, False):
        at = arrange(ORDER, ROOM, [label("view"), label("messages", room=graph, shown=shown)])
        assert at["view", False][1] == 596
    at = arrange(ORDER, ROOM, [label("view"), label("messages", room=graph)])
    assert at["messages", False] == (10 + 100 + GAP, 596, 100, 20)


def test_a_room_that_ends_far_above_has_a_line_of_its_own():
    graph = (24, 60, 900, 300)
    at = arrange(ORDER, ROOM, [label("view"), label("messages", room=graph)])
    assert at["view", False] == (10, 610, 100, 20)
    assert at["messages", False] == (24, 340, 100, 20)


def test_what_is_kept_free_under_a_piece_moves_only_that_piece():
    graph = (24, 60, 900, 556)
    at = arrange(ORDER, ROOM, [label("view"), label("messages", room=graph, lift=40)])
    assert at["view", False][1] == 596 and at["messages", False] == (24, 556, 100, 20)


def test_with_no_room_beside_what_is_open_that_gives_way():
    """A card over a label in the middle of a narrow window, and one at the right edge."""
    order = Order(left=("view",), right=("question",))
    pieces = [
        Piece("question", 476, 125, open=True),
        Piece("view", 485, 675, open=True, label=(286, 485)),
    ]
    at = arrange(order, (10, 37, 980, 675), pieces)
    question, view = at["question", True], at["view", True]
    assert question[0] + question[2] == 990 and view[0] + view[2] < question[0]
    wide = arrange(order, (10, 37, 1580, 675), pieces)
    assert wide["view", True][0] == 286  # room enough: it stays where it is


def test_an_open_body_keeps_clear_of_what_the_host_names_where_it_can():
    buttons = (960, 40, 50, 200)  # at the right, high up
    low, tall = body("talk", 300, 200), body("talk", 300, 500)
    assert arrange(ORDER, ROOM, [low], [buttons])["talk", True][0] == 710  # under them
    assert arrange(ORDER, ROOM, [tall], [buttons])["talk", True] == (654, 130, 300, 500)
    wide = body("talk", 980, 500)  # no room beside them: over them, inside the window
    assert arrange(ORDER, ROOM, [wide], [buttons])["talk", True] == (30, 130, 980, 500)
