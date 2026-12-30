"""The map of a window, its quiet zones, and where the speaking box stands on it (D103)."""

import math
import time

import pytest

from graphkit_core import avatar
from graphkit_core.avatar import Bars, may_shrink, stand
from graphkit_core.screen_map import (
    AREA,
    BUTTON,
    FOCUS,
    IN_USE,
    NODE,
    PANEL,
    SCOPE,
    Part,
    ScreenMap,
    area,
    around_all,
    framed,
    holds,
    inch_of,
    picture,
    shared,
)
from graphkit_core.space import Rect

SCREENS = [Rect(0, 60, 2560, 1300), Rect(0, 60, 3440, 1300)]
BOX = (420, 200)


def inches(screen, there):
    return math.dist(there.start, there.tip) / screen.inch


def test_zones_are_free_and_as_large_as_they_can_be():
    room = Rect(0, 0, 1600, 800)
    wall = Part(Rect(640, 0, 160, 800), PANEL)
    zones = ScreenMap(room, (wall,)).quiet()
    assert {z.at for z in zones} == {Rect(0, 0, 640, 800), Rect(800, 0, 800, 800)}
    assert not any(shared(z.at, wall.at) for z in zones)


def test_an_l_gives_two_zones_and_nearly_the_same_ones_count_once():
    room = Rect(0, 0, 1600, 800)
    corner = Part(Rect(800, 0, 800, 400), PANEL)
    zones = ScreenMap(room, (corner,)).quiet()
    assert {z.at for z in zones} == {Rect(0, 0, 800, 800), Rect(0, 400, 1600, 400)}
    small = Part(Rect(0, 0, 32, 32), BUTTON)
    assert len(ScreenMap(room, (small,)).quiet()) == 1


def test_a_full_window_has_no_zone_and_an_empty_one_is_one():
    room = Rect(10, 20, 1600, 800)
    assert ScreenMap(room, (Part(room, PANEL),)).quiet() == []
    assert [z.at for z in ScreenMap(room).quiet()] == [room]


def test_the_nearer_of_two_zones_is_worth_more():
    room, wall = Rect(0, 0, 1600, 800), Part(Rect(720, 0, 160, 800), PANEL)
    target = Part(Rect(1500, 300, 60, 30), BUTTON, FOCUS)
    zones = ScreenMap(room, (wall, target)).quiet()
    assert zones[0].at.x >= 880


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
    gaps = avatar.gaps(there.at, target)
    assert gaps[0] == 144 and (gaps[1] == 96 or not holds(room, target))
    assert there.start in avatar.corners(there.at)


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


def test_a_screen_that_talks_nonsense_is_not_believed():
    assert inch_of(109.0) == 109.0 and inch_of(0) == inch_of(25.4) == 96.0


def test_when_the_box_may_be_shrunk():
    assert may_shrink(True, (), False) and may_shrink(True, ("Next",), False)
    assert not may_shrink(False, (), False)  # nobody reads: its words are all there is
    assert not may_shrink(True, ("Carry on", "Stop"), False)
    assert not may_shrink(True, (), True)


def test_the_bars_are_the_last_moments_and_come_to_rest():
    bars = Bars()
    assert not bars.follow(None, 5.0)
    for i in range(1, 5):
        assert bars.follow(0.2 * i, 5.0 + avatar.BAR_STEP * i + 0.001)
    assert list(bars.levels)[-4:] == pytest.approx([0.2, 0.4, 0.6, 0.8])
    now = 5.0 + avatar.BAR_STEP * 5
    while bars.follow(None, now):
        now += 0.04
        assert now < 8
    assert not any(bars.levels)


def test_a_long_way_takes_longer():
    short, long = (avatar.glide_seconds(way, 3000, 0.45) for way in (100, 3000))
    assert 0.45 < short < 0.5 and long == pytest.approx(0.45 * avatar.SLOWEST)
    assert area(Rect(0, 0, -1, 5)) == 0


def test_the_panel_that_holds_the_focus_is_in_scope_but_not_a_large_one():
    room, row = SCREENS[0], Part(Rect(2300, 500, 200, 30), BUTTON, name="row")
    card, dock = Part(Rect(2060, 100, 480, 900), PANEL), Part(Rect(1000, 60, 1560, 1300), PANEL)
    other = Rect(100, 100, 50, 50)
    screen = picture(room, (row, card, dock), row, (other,), 109.0)
    assert screen.focus == row.at and screen.scope == (card.at, other) and screen.inch == 109.0
    assert len(screen.parts) == 4  # the focus is there once
    assert picture(room, (card,)).scope == ()


def test_while_the_person_reads_it_does_not_go_for_a_better_place():
    room, target = SCREENS[0], Rect(1230, 680, 100, 40)
    screen = ScreenMap(room, (Part(target, BUTTON, FOCUS),))
    far = Rect(300, 480, *BOX)
    assert stand(screen, BOX, far).at != far and stand(screen, BOX, far, reads=True).at == far
    on_it = Rect(1200, 600, *BOX)
    assert stand(screen, BOX, on_it, reads=True).at != on_it


def test_with_another_size_the_line_goes_on_from_the_same_corner():
    box = Rect(100, 100, 400, 200)
    small = avatar.kept_at(box, (120, 60), (500, 300))
    assert small == Rect(380, 240, 120, 60) and (500, 300) in avatar.corners(small)
    assert avatar.kept_at(box, (120, 60), None) == Rect(100, 100, 120, 60)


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


def test_labels_stand_against_the_box_off_each_other_and_off_the_main_line():
    screen, box = ScreenMap(SCREENS[0]), Rect(1000, 500, *BOX)
    start = (1420, 700)
    targets = [Rect(300, 550, 80, 30), Rect(1150, 1200, 80, 30), Rect(1200, 1250, 80, 30)]
    size = (180, 30)
    got = avatar.snuggle(box, [(size, t) for t in targets], screen, start)
    for i, at in enumerate(got):
        assert not any(shared(at, r) for r in (box, *got[:i], *got[i + 1 :]))
        near = Rect(at.x - 5, at.y - 5, at.width + 10, at.height + 10)
        assert any(shared(near, r) for r in (box, *got[:i], *got[i + 1 :]))  # close against it
        assert start not in avatar.corners(at)
    assert got[0].x < box.x and got[1].y > box.y + box.height  # each toward its own target


def test_a_frame_is_open_where_the_graph_goes_on():
    port = Rect(100, 100, 1000, 800)
    assert framed(Rect(200, 200, 300, 100), port) == (Rect(200, 200, 300, 100), frozenset())
    at, sides = framed(Rect(0, 200, 3000, 100), port)
    assert at == Rect(100, 200, 1000, 100) and sides == {"left", "right"}
    assert framed(Rect(2000, 0, 10, 10), port) is None
    assert around_all([Rect(0, 0, 10, 10), Rect(50, 40, 10, 10)], 5) == Rect(-5, -5, 70, 60)
    assert around_all([]) is None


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
