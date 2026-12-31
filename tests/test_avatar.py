"""The speaking box's line, its bracket and its labels (qt-graphkit D108)."""

import pytest

from graphkit_core import avatar
from graphkit_core.avatar import (
    BEST,
    CORNERS,
    HALF,
    MIDDLES,
    OFF,
    bracket,
    fold,
    kept_at,
    line,
    snuggle,
    stand,
    starts,
)
from graphkit_core.moving import PACE, PACES
from graphkit_core.options import Choices
from graphkit_core.screen_map import BUTTON, NODE, Part, ScreenMap, picture, shared
from graphkit_core.space import Rect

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
            assert not avatar._passes(a, b, BOX) and not avatar._passes(a, b, target)


def test_it_goes_to_the_top_where_the_way_to_a_side_runs_over_something():
    target = at(1560, 880)  # below, a little to the right: its left side is the nearest
    assert line(BOX, target) == ((1400, 700), (1560, 915))
    neighbour = Rect(1310, 870, 240, 70)  # which lies before that side
    start, tip = line(BOX, target, over=[neighbour])
    assert tip == (1680, 880) and not avatar._runs_over(start, tip, neighbour)
    far = Rect(100, 100, 240, 70)  # what lies elsewhere changes nothing
    assert line(BOX, target, over=[far]) == line(BOX, target)
    wall = [neighbour, Rect(1420, 740, 400, 110)]  # no way is free: the cleanest one
    assert line(BOX, target, over=wall) == line(BOX, target)
    screen = picture(ROOM, [Part(neighbour, NODE), Part(Rect(0, 0, 900, 900), "panel")])
    assert avatar.things(screen) == (neighbour,)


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
    assert right[0] - left[0] == 2 * avatar.INSET and left[0] < tip[0] < right[0]
    wide = Rect(600, 900, 900, 300)
    left, right = bracket(line(BOX, wide)[1], wide)
    assert right[0] - left[0] == 2 * avatar.INSET
    assert bracket((100, 914), row) == ((100, 900), (100, 928))  # from the side: its height


def test_with_another_size_the_line_goes_on_from_the_middle_of_the_same_side():
    assert kept_at(BOX, (120, 60), (1400, 600)) == Rect(1280, 570, 120, 60)  # the right side
    assert kept_at(BOX, (120, 60), (1200, 500)) == Rect(1140, 500, 120, 60)  # the top
    small = kept_at(BOX, (120, 60), (1000, 600))
    assert (1000, 600) in starts(small, MIDDLES)


def test_a_label_stands_on_the_side_of_its_target_and_the_options_take_what_is_left():
    main, also = at(600, 520), at(1080, 1000)  # the box points left; the other one is below it
    screen = picture(ROOM, [Part(also, NODE)], Part(main, NODE))
    start = line(BOX, main)[0]
    assert start == (1000, 600)
    (label,) = snuggle(BOX, [((180, 30), also)], screen, start)
    assert label.y == BOX.y + BOX.height + avatar.GAP  # below the box, toward its target
    a, b = line(label, also)
    assert b[1] == also.y and a[1] == label.y + label.height  # straight down, to its top
    bubble = fold(BOX, (300, 160), screen, start, [label], lines=[(a, b)])
    assert not shared(bubble, label) and not shared(bubble, BOX)
    assert not avatar._passes(a, b, bubble)  # nor on the label's line
    way = line(BOX, main)
    assert not avatar._passes(*way, label) and not avatar._passes(*way, bubble)
    alone = fold(BOX, (300, 160), screen, start)
    assert not shared(alone, BOX)
    for how in (CORNERS, MIDDLES):  # a label's line follows the same pick
        (other,) = snuggle(BOX, [((180, 30), also)], screen, start, how=how)
        assert line(other, also, how)[0] in starts(other, how)


def test_the_lines_of_two_labels_do_not_cross():
    box = Rect(1000, 300, 400, 200)
    upper, lower = at(700, 480), at(700, 700)  # both below it to the left, one above the other
    screen = ScreenMap(ROOM, (Part(upper, NODE), Part(lower, NODE)))
    for targets in ((upper, lower), (lower, upper)):  # in whichever order the script names them
        got = snuggle(box, [((180, 30), t) for t in targets], screen, None)
        first, second = (line(label, t) for label, t in zip(got, targets, strict=True))
        assert not avatar._cross(*first, *second)
    under = Rect(1000, 538, 180, 30)  # where the second would stand, were it only for the way
    assert avatar._cross(*line(got[0], lower), *line(under, upper))
    assert not avatar._cross((0, 0), (10, 10), (20, 0), (30, 10))


def test_a_line_runs_over_no_label_and_the_options_may_stand_beyond_one():
    box, drill = Rect(1890, 1740, 470, 130), Rect(1030, 1870, 150, 60)  # far to its left
    apart = Rect(600, 1500, 200, 40)  # and something up there that has nothing to do with it
    screen = ScreenMap(Rect(0, 0, 2560, 2800), (Part(drill, NODE),))
    got = snuggle(box, [((120, 32), drill), ((240, 32), apart)], screen, None)
    ways = [line(label, t) for label, t in zip(got, (drill, apart), strict=True)]
    for way in ways:
        assert not any(avatar._passes(*way, label) for label in got)
    low = Rect(0, 0, 2560, 400)  # so little room that the options do not fit beside the box
    box = Rect(10, 300, 420, 90)
    bar = Part(Rect(440, 250, 60, 140), "in use")
    (label,) = snuggle(box, [((240, 32), Rect(40, 20, 300, 30))], ScreenMap(low, (bar,)), None)
    bubble = fold(box, (330, 160), ScreenMap(low, (bar,)), None, [label])
    assert not any(shared(bubble, r) for r in (box, label, bar.at)) and avatar.holds(low, bubble)


def test_the_box_stands_as_it_did_and_its_line_is_the_one_that_is_drawn():
    target = Rect(300, 200, 90, 40)
    screen = ScreenMap(ROOM, (Part(target, BUTTON, "focus"),))
    for how in (BEST, CORNERS, MIDDLES):
        there = stand(screen, (400, 200), how=how)
        assert (there.start, there.tip) == line(there.at, target, how)
        gaps = avatar.gaps(there.at, target)
        assert [g / screen.inch for g in gaps] == pytest.approx(OFF, abs=0.02)


def test_the_pace_that_was_the_quickest_is_the_middle_now():
    offered = [k for k, _ in Choices((PACE,)).offered("pace")]
    assert offered == ["0.2", "0.3", "0.45"]
    assert PACES["0.2"].fastest > PACES["0.3"].fastest > PACES["0.45"].fastest
    assert OFF == (1.5, 0.75)
