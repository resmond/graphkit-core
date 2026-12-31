"""What a step refers to beside its target: the labels and where they stand (D104 to D108)."""

from graphkit_core.screen_map import NODE, Part, ScreenMap, holds, passes, picture, shared
from graphkit_core.space import Rect
from graphkit_core.speaking_box import referred
from graphkit_core.speaking_box.lines import corners, cross, line, starts
from graphkit_core.speaking_box.referred import ALONE, KINDS, Also, Around, Ticks, snuggle
from graphkit_core.speaking_box.stand import beside

ROOM = Rect(0, 0, 2560, 1400)
SCREENS = [Rect(0, 60, 2560, 1300), Rect(0, 60, 3440, 1300)]
BOX = Rect(1000, 500, 400, 200)
SIZE = (420, 200)
NODE_SIZE = (240, 70)


def at(x: int, y: int) -> Rect:
    return Rect(x, y, *NODE_SIZE)


def test_labels_stand_against_the_box_off_each_other_and_off_the_main_line():
    screen, box = ScreenMap(SCREENS[0]), Rect(1000, 500, *SIZE)
    start = (1420, 700)
    targets = [Rect(300, 550, 80, 30), Rect(1150, 1200, 80, 30), Rect(1200, 1250, 80, 30)]
    size = (180, 30)
    got = snuggle(box, [(size, t) for t in targets], screen, start)
    for i, at in enumerate(got):
        assert not any(shared(at, r) for r in (box, *got[:i], *got[i + 1 :]))
        near = Rect(at.x - 5, at.y - 5, at.width + 10, at.height + 10)
        assert any(shared(near, r) for r in (box, *got[:i], *got[i + 1 :]))  # close against it
        assert start not in corners(at)
    assert got[0].x < box.x and got[1].y > box.y + box.height  # each toward its own target


def test_a_label_stands_on_the_side_of_its_target_and_the_options_take_what_is_left():
    main, also = at(600, 520), at(1080, 1000)  # the box points left; the other one is below it
    screen = picture(ROOM, [Part(also, NODE)], Part(main, NODE))
    start = line(BOX, main)[0]
    assert start == (1000, 600)
    (label,) = snuggle(BOX, [((180, 30), also)], screen, start)
    assert label.y == BOX.y + BOX.height + referred.GAP  # below the box, toward its target
    a, b = line(label, also)
    assert b[1] == also.y and a[1] == label.y + label.height  # straight down, to its top
    bubble = beside(BOX, (300, 160), screen, start, [label], lines=[(a, b)])
    assert not shared(bubble, label) and not shared(bubble, BOX)
    assert not passes(a, b, bubble)  # nor on the label's line
    way = line(BOX, main)
    assert not passes(*way, label) and not passes(*way, bubble)
    alone = beside(BOX, (300, 160), screen, start)
    assert not shared(alone, BOX)
    assert line(label, also)[0] in starts(label)  # a label's line follows the same rule


def test_the_lines_of_two_labels_do_not_cross():
    box = Rect(1000, 300, 400, 200)
    upper, lower = at(700, 480), at(700, 700)  # both below it to the left, one above the other
    screen = ScreenMap(ROOM, (Part(upper, NODE), Part(lower, NODE)))
    for targets in ((upper, lower), (lower, upper)):  # in whichever order the script names them
        got = snuggle(box, [((180, 30), t) for t in targets], screen, None)
        first, second = (line(label, t) for label, t in zip(got, targets, strict=True))
        assert not cross(*first, *second)
    under = Rect(1000, 538, 180, 30)  # where the second would stand, were it only for the way
    assert cross(*line(got[0], lower), *line(under, upper))
    assert not cross((0, 0), (10, 10), (20, 0), (30, 10))


def test_a_line_runs_over_no_label_and_the_options_may_stand_beyond_one():
    box, drill = Rect(1890, 1740, 470, 130), Rect(1030, 1870, 150, 60)  # far to its left
    apart = Rect(600, 1500, 200, 40)  # and something up there that has nothing to do with it
    screen = ScreenMap(Rect(0, 0, 2560, 2800), (Part(drill, NODE),))
    got = snuggle(box, [((120, 32), drill), ((240, 32), apart)], screen, None)
    ways = [line(label, t) for label, t in zip(got, (drill, apart), strict=True)]
    for way in ways:
        assert not any(passes(*way, label) for label in got)
    low = Rect(0, 0, 2560, 400)  # so little room that the options do not fit beside the box
    box = Rect(10, 300, 420, 90)
    bar = Part(Rect(440, 250, 60, 140), "in use")
    (label,) = snuggle(box, [((240, 32), Rect(40, 20, 300, 30))], ScreenMap(low, (bar,)), None)
    bubble = beside(box, (330, 160), ScreenMap(low, (bar,)), None, [label])
    assert not any(shared(bubble, r) for r in (box, label, bar.at)) and holds(low, bubble)


def test_a_label_has_a_check_box_only_where_it_is_needed():
    kinds = [Also("x", "x", k).ticks for k in KINDS]
    assert kinds == [False, False, True]
    assert Also("x", "x", tick=True).ticks and not Also("x", "x", KINDS[2], False).ticks


def test_a_label_does_not_lie_on_its_own_target():
    row, box = Rect(21, 1205, 470, 32), Rect(98, 962, 360, 256)
    (at,) = snuggle(box, [((207, 34), row)], ScreenMap(ROOM), None, gaps=(28,))
    assert not shared(at, row) and not shared(at, box)


# ---- which labels are ticked ----
USES, PARTS = Also("node:paths", "it uses this"), Also("node:views", "one of its parts")
LATER = Also("explorer:journey", "for later", "standing")
STEP = Around(scope=("card:view",), also=(USES, PARTS, LATER))


def test_a_tick_takes_that_label_away_and_is_no_gate():
    ticks = Ticks()
    assert ticks.refer(STEP) == ((1, USES), (2, PARTS), (3, LATER))
    ticks.tick(USES)
    assert ticks.labelled() == ((2, PARTS), (3, LATER))  # the others keep their numbers
    assert ticks.meant(["node:drill", "node:paths", "node:views", "node:drill"]) == [
        "node:drill",
        "node:views",
    ]  # what was ticked is dimmed with the rest
    other = Around(also=(PARTS,))
    assert ticks.refer(other) == ((1, PARTS),)  # nothing waited for the tick
    assert ticks.refer(STEP) == ((1, USES), (2, PARTS), (3, LATER))  # back at it: there again


def test_over_a_pause_what_was_ticked_stays_ticked():
    ticks = Ticks()
    ticks.refer(STEP)
    ticks.tick(PARTS)
    ticks.done()  # the guide is paused: nothing is referred to
    assert ticks.around == ALONE and ticks.labelled() == () and ticks.meant(["node:views"])
    assert ticks.refer(STEP) == ((1, USES), (3, LATER))  # the same step goes on
    ticks.done()
    ticks.done()  # twice: it was ALONE already, and what was kept is kept
    assert ticks.refer(STEP) == ((1, USES), (3, LATER))
    ticks.done()
    assert ticks.refer(Around(also=(USES,))) == ((1, USES),)  # another step came instead
    assert ticks.refer(STEP) == ((1, USES), (2, PARTS), (3, LATER))


def test_a_label_that_stands_apart_stays_from_step_to_step_until_it_is_ticked():
    ticks = Ticks()
    ticks.refer(STEP)
    later = Around(also=(LATER,))
    assert ticks.refer(later) == ((1, LATER),)
    ticks.tick(LATER)
    assert ticks.labelled() == () and ticks.known == {"explorer:journey"}
    assert ticks.meant(["explorer:journey"]) == ["explorer:journey"]  # it was never about the step
    assert ticks.refer(STEP) == ((1, USES), (2, PARTS))  # done with, at every step
    ticks.off()  # the box is put away: that is remembered
    assert ticks.refer(STEP) == ((1, USES), (2, PARTS))
    ticks.forget()  # the script is over
    assert ticks.around == ALONE and ticks.refer(STEP) == ((1, USES), (2, PARTS), (3, LATER))
