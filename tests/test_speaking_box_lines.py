"""The lines of the speaking box: where one leaves, where it meets, how it ends (D106 to D108)."""

import pytest

from graphkit_core.screen_map import NODE, Part, passes, picture
from graphkit_core.space import Rect
from graphkit_core.speaking_box import lines
from graphkit_core.speaking_box.lines import (
    ARROW,
    BALL,
    BEST,
    BRACKET,
    CORNERS,
    HALF,
    MIDDLES,
    bracket,
    end_for,
    line,
    starts,
)

ROOM = Rect(0, 0, 2560, 1400)
BOX = Rect(1000, 500, 400, 200)
NODE_SIZE = (240, 70)


def at(x: int, y: int) -> Rect:
    return Rect(x, y, *NODE_SIZE)


def test_a_line_may_leave_the_box_at_eight_places_or_at_some_of_them():
    assert len(set(starts(BOX))) == 8
    assert set(starts(BOX, CORNERS)) | set(starts(BOX, MIDDLES)) == set(starts(BOX))
    assert (1400, 600) in starts(BOX, MIDDLES) and (1200, 500) in starts(BOX, MIDDLES)
    assert (1400, 700) in starts(BOX, CORNERS)
    label = Rect(1000, 710, 180, 30)  # low: its ends and its middles, unless corners are asked for
    assert set(starts(label)) == set(starts(label, MIDDLES)) != set(starts(label, CORNERS))
    assert line(label, at(600, 800))[0] == (1000, 725)  # aslant, and yet from its end


@pytest.mark.parametrize(
    ("target", "start", "tip"),
    [
        (at(1700, 565), (1400, 600), (1700, 600)),  # straight out to the right: from the middle
        (at(500, 565), (1000, 600), (740, 600)),  # and to the left
        (at(1080, 900), (1200, 700), (1200, 900)),  # straight below: from the middle, to the top
        (at(1080, 200), (1200, 500), (1200, 270)),  # straight above
        (at(1600, 800), (1400, 700), (1600, 835)),  # aslant: from the corner, to the side
        (at(600, 250), (1000, 500), (840, 285)),
    ],
)
def test_the_middle_where_it_lies_straight_out_and_a_corner_where_it_lies_aslant(
    target, start, tip
):
    assert line(BOX, target) == (start, tip)


def test_it_meets_a_side_sooner_than_the_top_and_never_runs_along_an_edge():
    beside = at(1500, 760)  # a little to the right, and lower: its left side is nearer by far
    assert line(BOX, beside)[1] == (1500, 795)
    below = at(1440, 1100)  # nearly straight below: along its left side the line would run
    start, tip = line(BOX, below)
    assert tip == (1560, 1100) and start == (1400, 700)
    for how in (BEST, CORNERS, MIDDLES):  # and it never runs through the box or its target
        for target in (beside, below, at(300, 100), at(1080, 60), at(2200, 620)):
            a, b = line(BOX, target, how)
            assert a in starts(BOX, how)
            assert not passes(a, b, BOX) and not passes(a, b, target)


def test_it_goes_to_the_top_where_the_way_to_a_side_runs_over_something():
    target = at(1560, 880)  # below, a little to the right: its left side is the nearest
    assert line(BOX, target) == ((1400, 700), (1560, 915))
    neighbour = Rect(1310, 870, 240, 70)  # which lies before that side
    start, tip = line(BOX, target, over=[neighbour])
    assert tip == (1680, 880) and not lines.runs_over(start, tip, neighbour)
    far = Rect(100, 100, 240, 70)  # what lies elsewhere changes nothing
    assert line(BOX, target, over=[far]) == line(BOX, target)
    wall = [neighbour, Rect(1420, 740, 400, 110)]  # no way is free: the cleanest one
    assert line(BOX, target, over=wall) == line(BOX, target)
    screen = picture(ROOM, [Part(neighbour, NODE), Part(Rect(0, 0, 900, 900), "panel")])
    assert lines.things(screen) == (neighbour,)


def test_it_does_not_run_back_along_the_box_it_leaves():
    row = Rect(2300, 830, 200, 30)
    box = Rect(1592, 932, 420, 200)  # below it, to the left
    rows = [Rect(2100, y, 400, 30) for y in range(640, 1280, 50) if y != 840]
    start, tip = line(box, row, over=rows)  # rather over a row than along its own top
    assert start == (2012, 932) and tip == (2300, 845)


def test_from_corners_only_or_middles_only_it_is_the_best_of_those():
    right = at(1700, 565)
    assert line(BOX, right, CORNERS)[0] in ((1400, 500), (1400, 700))
    aslant = at(1600, 800)
    assert line(BOX, aslant, MIDDLES)[0] in ((1400, 600), (1200, 700))


def test_a_bracket_lies_along_the_whole_edge_that_the_line_meets():
    node = at(1080, 900)
    assert bracket((1080, 935), node) == ((1080, 900), (1080, 970))  # a side: its height
    assert bracket((1200, 900), node) == ((1080, 900), (1320, 900))  # the top: its width
    assert bracket((1200, 970), node, HALF) == ((1140, 970), (1260, 970))  # or half of it


def test_of_a_row_or_something_very_wide_a_bracket_has_only_a_part():
    row = Rect(100, 900, 400, 28)
    start, tip = line(Rect(150, 500, 400, 200), row)  # straight above it
    assert tip[1] == row.y and row.x < tip[0] < row.x + row.width
    left, right = bracket(tip, row)
    assert right[0] - left[0] == 2 * lines.INSET and left[0] < tip[0] < right[0]
    wide = Rect(600, 900, 900, 300)
    left, right = bracket(line(BOX, wide)[1], wide)
    assert right[0] - left[0] == 2 * lines.INSET
    assert bracket((100, 914), row) == ((100, 900), (100, 928))  # from the side: its height


def test_a_line_ends_as_its_target_needs():
    box, row, wall = Rect(0, 0, 120, 60), Rect(0, 0, 400, 30), Rect(0, 0, 900, 600)
    assert [end_for(box, False), end_for(row, False), end_for(wall, True)] == [
        ARROW,
        BRACKET,
        BALL,
    ]
    assert end_for(row, False, ARROW) == ARROW
