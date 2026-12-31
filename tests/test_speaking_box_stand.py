"""Where the speaking box stands on the map of a window (D103, D107)."""

import math
import time

import pytest

from graphkit_core.components import words
from graphkit_core.screen_map import (
    AREA,
    BUTTON,
    FOCUS,
    IN_USE,
    KEPT,
    NODE,
    PANEL,
    SCOPE,
    WORDS,
    Part,
    ScreenMap,
    apart,
    around_all,
    holds,
    picture,
    shared,
)
from graphkit_core.space import Rect
from graphkit_core.speaking_box.lines import corners, line, middles, starts
from graphkit_core.speaking_box.stand import OFF, Put, gaps, kept_at, stand

ROOM = Rect(0, 0, 2560, 1400)
SCREENS = [Rect(0, 60, 2560, 1300), Rect(0, 60, 3440, 1300)]
BOX = (420, 200)
WAS = Rect(1000, 500, 400, 200)  # a box that stood there


def inches(screen, there):
    return math.dist(there.start, there.tip) / screen.inch


@pytest.mark.parametrize("room", SCREENS)
@pytest.mark.parametrize("right", [True, False])
@pytest.mark.parametrize("low", [True, False])
def test_near_a_corner_the_box_stands_toward_the_middle(room, right, low):
    x = room.width - 140 if right else 40
    y = room.y + room.height + 4 if low else room.y + 10
    target = Rect(x, y, 90, 30)
    screen = ScreenMap(room, (Part(target, BUTTON, FOCUS),))
    there = stand(screen, BOX)
    assert (there.at.x + BOX[0] <= target.x + 45) == right
    assert (there.at.y + BOX[1] <= target.y) == low
    off = gaps(there.at, target)
    assert off[0] == 144 and (off[1] == 72 or not holds(room, target))
    assert there.start in starts(there.at)


def test_what_is_in_scope_is_never_covered_and_the_line_gets_longer():
    room = SCREENS[0]
    card = Rect(2060, 100, 480, 900)
    row = Rect(2300, 500, 200, 30)
    parts = Part(row, BUTTON, FOCUS), Part(card, PANEL, SCOPE)
    screen = ScreenMap(room, parts)
    there = stand(screen, BOX)
    assert not shared(there.at, card)
    assert there.at.x + BOX[0] <= card.x and inches(screen, there) > 2


def test_in_the_middle_the_free_side_decides():
    room, target = SCREENS[0], Rect(1230, 680, 100, 40)
    nodes = tuple(
        Part(Rect(x, y, 150, 60), NODE)
        for x in range(1240, 2500, 170)
        for y in range(80, 1300, 90)
        if not shared(Rect(x, y, 150, 60), target)
    )
    there = stand(ScreenMap(room, (Part(target, NODE, FOCUS), *nodes)), BOX)
    assert there.at.x + BOX[0] <= 1240 and not any(shared(there.at, n.at) for n in nodes)


def test_a_large_target_is_framed_and_its_nodes_stay_free():
    room = SCREENS[0]
    nodes = tuple(Part(Rect(x, 300, 200, 80), NODE) for x in range(200, 2200, 300))
    screen = ScreenMap(room, (Part(room, PANEL, FOCUS), *nodes))
    there = stand(screen, BOX)
    assert screen.large and there.start is there.tip is None
    assert not any(shared(there.at, n.at) for n in nodes) and holds(room, there.at)


def test_it_stays_while_that_is_nearly_as_good_and_goes_when_it_covers_something():
    room, target = SCREENS[0], Rect(1230, 680, 100, 40)
    parts = (Part(target, BUTTON, FOCUS),)
    first = stand(ScreenMap(room, parts), BOX)
    moved = Rect(target.x + 20, target.y + 10, 100, 40)
    assert stand(ScreenMap(room, (Part(moved, BUTTON, FOCUS),)), BOX, first.at).at == first.at
    note = Part(first.at, IN_USE)
    assert not shared(stand(ScreenMap(room, (*parts, note)), BOX, first.at).at, first.at)


def test_a_box_larger_than_the_room_is_kept_in_it():
    room = Rect(0, 0, 300, 200)
    there = stand(ScreenMap(room, (Part(Rect(100, 80, 40, 20), BUTTON, FOCUS),)), (900, 500))
    assert there.at == room


def test_a_crowded_window_is_measured_quickly():
    room = SCREENS[1]
    parts = tuple(
        Part(Rect(x, y, 90, 30), NODE) for x in range(0, 3400, 170) for y in range(60, 1340, 75)
    )
    began = time.perf_counter()
    stand(ScreenMap(room, (Part(Rect(1700, 700, 90, 30), NODE, FOCUS), *parts)), BOX)
    assert time.perf_counter() - began < 1.0  # it takes about a tenth of that


def test_while_the_person_reads_it_does_not_go_for_a_better_place():
    room, target = SCREENS[0], Rect(1230, 680, 100, 40)
    screen = ScreenMap(room, (Part(target, BUTTON, FOCUS),))
    far = Rect(300, 480, *BOX)
    assert stand(screen, BOX, far).at != far and stand(screen, BOX, far, reads=True).at == far
    on_it = Rect(1200, 600, *BOX)
    assert stand(screen, BOX, on_it, reads=True).at != on_it


def test_with_another_size_the_line_goes_on_from_the_same_corner():
    box = Rect(100, 100, 400, 200)
    small = kept_at(box, (120, 60), (500, 300))
    assert small == Rect(380, 240, 120, 60) and (500, 300) in corners(small)
    assert kept_at(box, (120, 60), None) == Rect(100, 100, 120, 60)


def test_with_another_size_the_line_goes_on_from_the_middle_of_the_same_side():
    assert kept_at(WAS, (120, 60), (1400, 600)) == Rect(1280, 570, 120, 60)  # the right side
    assert kept_at(WAS, (120, 60), (1200, 500)) == Rect(1140, 500, 120, 60)  # the top
    small = kept_at(WAS, (120, 60), (1000, 600))
    assert (1000, 600) in middles(small)


def test_the_line_comes_to_a_row_by_the_shortest_way_over_its_card():
    room, card = SCREENS[0], Rect(2060, 600, 480, 720)
    row = Part(Rect(2300, 830, 200, 30), BUTTON, name="row")
    rows = [Part(Rect(2100, y, 400, 30), BUTTON) for y in range(640, 1280, 50) if y != 840]
    nodes = [Part(Rect(x, 640, 110, 150), NODE) for x in range(900, 2000, 220)]
    screen = picture(room, [row, Part(card, PANEL), *rows, *nodes], row)
    there = stand(screen, BOX)
    grown = Rect(card.x - 9, card.y - 9, card.width + 18, card.height + 18)
    assert not shared(there.at, grown)  # with room between
    assert inches(screen, there) < 1.25 * (row.at.x - card.x) / 96 + 0.3


def test_the_frame_around_all_the_nodes_is_pointed_at_from_outside():
    nodes = [Part(Rect(x, 700, 60, 30), NODE) for x in (1000, 1300)]
    hull = Part(Rect(990, 690, 380, 50), AREA, FOCUS)
    screen = picture(SCREENS[0], nodes, hull)
    there = stand(screen, BOX, Rect(1010, 600, *BOX))
    assert not screen.large and there.tip is not None and not shared(there.at, hull.at)


def test_what_is_said_of_a_window_stands_beside_it_if_there_is_room():
    room = SCREENS[0]
    dock, graph = Part(Rect(0, 60, 600, 1300), PANEL), Part(Rect(610, 60, 1950, 1300), PANEL, FOCUS)
    there = stand(picture(room, [dock], graph), BOX, Rect(1500, 600, *BOX))
    assert there.at.x + BOX[0] <= 610


def test_the_box_stands_as_it_did_and_its_line_is_the_one_that_is_drawn():
    target = Rect(300, 200, 90, 40)
    screen = ScreenMap(ROOM, (Part(target, BUTTON, "focus"),))
    there = stand(screen, (400, 200))
    assert (there.start, there.tip) == line(there.at, target)
    off = gaps(there.at, target)
    assert [g / screen.inch for g in off] == pytest.approx(OFF, abs=0.02)


def test_equal_targets_have_the_box_near_them_in_the_panel_they_are_in():
    graph, side = Rect(300, 0, 1700, 1000), Rect(0, 0, 300, 1000)
    nodes = [Rect(800, 400, 80, 40), Rect(1100, 500, 80, 40)]
    parts = [Part(graph, PANEL), Part(side, PANEL), *(Part(n, NODE) for n in nodes)]
    screen = picture(Rect(0, 0, 2000, 1000), parts, None, nodes, toward=around_all(nodes))
    at = stand(screen, (300, 200)).at
    assert holds(graph, at) and not any(shared(at, n) for n in nodes)
    assert apart(at, around_all(nodes)) < 2.5 * screen.inch


@pytest.mark.parametrize("off", [(1.0, 0.5), (1.5, 1.0), (2.0, 1.5)])
@pytest.mark.parametrize("target", [Rect(900, 500, 700, 300), Rect(300, 200, 90, 40)])
def test_to_the_side_and_up_or_down_it_stands_as_far_as_one_wants(off, target):
    kind = AREA if target.width > 100 else BUTTON
    screen = picture(ROOM, [], Part(target, kind))
    there = stand(screen, (400, 200), off=off)
    assert [n / screen.inch for n in gaps(there.at, target)] == pytest.approx(off, abs=0.02)


def test_where_a_corner_is_taken_the_next_one_is_and_else_it_stands_straight_beside():
    target = Rect(300, 200, 90, 40)
    off = (1.5, 1.0)
    first = stand(picture(ROOM, [], Part(target, BUTTON)), (400, 200), off=off).at
    assert first.x > target.x and first.y > target.y  # toward the middle
    note = Part(Rect(first.x, first.y, 2000, 1000), WORDS)
    other = stand(picture(ROOM, [note], Part(target, BUTTON)), (400, 200), off=off).at
    assert not shared(other, note.at)
    low = Rect(0, 0, 2560, 260)  # no room above it, and none below
    beside = stand(picture(low, [], Part(Rect(300, 100, 90, 40), BUTTON)), (400, 200)).at
    assert gaps(beside, Rect(300, 100, 90, 40)) == (144, 0)


def test_where_a_panel_opens_is_left_free_but_not_at_any_price():
    target = Rect(300, 200, 90, 40)
    first = stand(picture(ROOM, [], Part(target, BUTTON)), (400, 200)).at
    kept = Part(first, KEPT)
    assert not shared(stand(picture(ROOM, [kept], Part(target, BUTTON)), (400, 200)).at, first)
    everywhere = [Part(ROOM, KEPT), Part(Rect(900, 0, 1660, 1400), IN_USE)]
    there = stand(picture(ROOM, everywhere, Part(target, BUTTON)), (400, 200)).at
    assert not shared(there, everywhere[1].at)


def test_a_dragged_box_stays_where_it_was_put_until_the_work_moves_on():
    put, there = Put(), Rect(700, 520, 400, 200)
    assert not put.held and not put.stays(())  # it stands by the rules
    put.by_hand(Rect(650, 500, 400, 200))  # on its way, under the hand
    put.by_hand(there)
    assert put.held and put.value.value == there
    assert (put.value.by, put.value.until) == (words.HAND, words.WORK_MOVES_ON)
    put.let_go(())
    assert put.stays(()) and put.stays(())  # as often as the window is looked at again
    put.release()  # the next step
    assert not put.held and put.value.by == words.RULE and not put.stays(())


def test_it_lets_go_when_something_is_put_on_it_that_was_not_under_it():
    put, panel = Put(), Rect(600, 600, 300, 200)
    put.by_hand(Rect(700, 520, 400, 200))
    put.let_go((panel,))  # the person put it on the scriptpath: that is theirs to do
    assert put.stays((panel,)) and put.stays(())
    other = Rect(900, 500, 100, 100)
    assert not put.stays((panel, other)) and not put.held  # then something else came to lie on it
    assert not put.stays((panel,))  # and it does not come back by itself
