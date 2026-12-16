"""Packed tree layout (D62): properties, not exact coordinates."""

import pytest

from graphkit_core.model import PHANTOM_ROOM, packed_tree

SMALL, BIG = (160.0, 40.0), (420.0, 260.0)


def boxes(pos, size):
    return {
        n: (x - size(n)[0] / 2, y - size(n)[1] / 2, size(n)[0], size(n)[1])
        for n, (x, y) in pos.items()
    }


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def test_children_right_of_parent_one_row_per_leaf():
    kids = {"c": ["f", "fd"], "f": ["f2"]}
    pos = packed_tree("c", kids, lambda n: SMALL)
    assert pos["f"][0] > pos["c"][0] and pos["f2"][0] > pos["f"][0]
    assert pos["f"][1] == pos["c"][1] == pos["f2"][1]  # a first child shares its parent's row
    assert pos["fd"][1] > pos["f2"][1]  # a later child opens a row below


def test_no_overlaps_with_mixed_sizes():
    kids = {"a": ["b", "c", "d"], "b": ["e", "f"], "d": ["g"]}
    size = lambda n: BIG if n in ("b", "g") else SMALL  # noqa: E731
    pos = packed_tree("a", kids, size, rich=("b", "g"))
    bs = list(boxes(pos, size).values())
    assert not any(overlap(p, q) for i, p in enumerate(bs) for q in bs[i + 1 :])


def test_columns_sized_to_their_nodes():
    pos = packed_tree("a", {"a": ["b"], "b": ["c"]}, lambda n: SMALL, column_gap=10)
    assert pos["b"][0] - pos["a"][0] == pytest.approx(SMALL[0] + 10)


def test_a_lead_to_a_rich_card_goes_first():
    kids = {"c": ["f", "fd", "fi"], "fi": ["x"]}
    pos = packed_tree("c", kids, lambda n: SMALL, rich=("x",))
    assert (
        pos["fi"][1] == pos["c"][1] == pos["x"][1]
    )  # rich cards stand in a row, as a clause reads
    assert pos["f"][1] > pos["fi"][1]


def test_siblings_keep_their_order_otherwise():
    pos = packed_tree("c", {"c": ["a", "b", "d"]}, lambda n: SMALL)
    assert pos["a"][1] < pos["b"][1] < pos["d"][1]


def test_room_for_phantoms_beside_the_cursor():
    kids = {"c": ["f"], "f": ["f2"]}
    pos = packed_tree("c", kids, lambda n: SMALL, cursor="f", phantom_room=(300.0, 200.0))
    assert pos[PHANTOM_ROOM][0] > pos["f"][0]
    assert pos[PHANTOM_ROOM][1] > pos["f2"][1]  # the cursor's last child


def test_rich_not_in_the_tree_is_ignored():
    pos = packed_tree("c", {"c": ["a", "b"]}, lambda n: SMALL, rich=("zz",))
    assert pos["a"][1] < pos["b"][1]


def test_not_a_tree_raises():
    with pytest.raises(ValueError):
        packed_tree("a", {"a": ["b", "c"], "b": ["c"]}, lambda n: SMALL)


def test_given_children_are_not_changed():
    kids = {"c": ["a", "b"]}
    packed_tree("c", kids, lambda n: SMALL, rich=("b",), cursor="c", phantom_room=(1.0, 1.0))
    assert kids == {"c": ["a", "b"]}


def test_placer_gives_top_left_corners_from_drawn_sizes():
    from graphkit_core.model import packed_placer

    place = packed_placer("c", {"c": ["f"]}, cursor="f", phantom_room=(300.0, 200.0))
    sizes = {"c": SMALL, "f": BIG}
    pos, boxes = place(lambda n: sizes[n])
    centres = packed_tree(
        "c", {"c": ["f"]}, lambda n: sizes[n], cursor="f", phantom_room=(300.0, 200.0)
    )
    assert pos["f"] == (centres["f"][0] - BIG[0] / 2, centres["f"][1] - BIG[1] / 2)
    assert PHANTOM_ROOM in pos and boxes == ()


def test_placer_tree_nodes_not_drawn_take_no_room():
    from graphkit_core.model import packed_placer

    place = packed_placer("c", {"c": ["gone", "f"]})
    sizes = {"c": SMALL, "f": SMALL}
    pos, _ = place(lambda n: sizes[n])
    assert pos["f"][1] > pos["c"][1]  # a later child, still a row of its own
