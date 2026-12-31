"""The map of a window and its quiet zones (D103)."""

from graphkit_core.screen_map import (
    AREA,
    BUTTON,
    FOCUS,
    PANEL,
    Part,
    ScreenMap,
    around_all,
    framed,
    holds,
    inch_of,
    picture,
    shared,
)
from graphkit_core.space import Rect

SCREENS = [Rect(0, 60, 2560, 1300), Rect(0, 60, 3440, 1300)]
ROOM = Rect(0, 0, 2560, 1400)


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


def test_a_screen_that_talks_nonsense_is_not_believed():
    assert inch_of(109.0) == 109.0 and inch_of(0) == inch_of(25.4) == 96.0


def test_the_panel_that_holds_the_focus_is_in_scope_but_not_a_large_one():
    room, row = SCREENS[0], Part(Rect(2300, 500, 200, 30), BUTTON, name="row")
    card, dock = Part(Rect(2060, 100, 480, 900), PANEL), Part(Rect(1000, 60, 1560, 1300), PANEL)
    other = Rect(100, 100, 50, 50)
    screen = picture(room, (row, card, dock), row, (other,), 109.0)
    assert screen.focus == row.at and screen.scope == (card.at, other) and screen.inch == 109.0
    assert len(screen.parts) == 4  # the focus is there once
    assert picture(room, (card,)).scope == ()


def test_a_frame_is_open_where_the_graph_goes_on():
    port = Rect(100, 100, 1000, 800)
    assert framed(Rect(200, 200, 300, 100), port) == (Rect(200, 200, 300, 100), frozenset())
    at, sides = framed(Rect(0, 200, 3000, 100), port)
    assert at == Rect(100, 200, 1000, 100) and sides == {"left", "right"}
    assert framed(Rect(2000, 0, 10, 10), port) is None
    assert around_all([Rect(0, 0, 10, 10), Rect(50, 40, 10, 10)], 5) == Rect(-5, -5, 70, 60)
    assert around_all([]) is None


def test_all_the_nodes_are_pointed_at_from_outside_until_they_fill_the_view():
    whole = Part(Rect(600, 500, 1200, 300), AREA)
    assert not picture(ROOM, [], whole).large
    assert picture(ROOM, [], Part(Rect(20, 20, 2500, 1300), AREA)).large


def test_with_no_focus_the_box_goes_toward_what_is_meant():
    near = Rect(1900, 1000, 300, 200)
    zones = [z.at for z in ScreenMap(ROOM, (), toward=near).quiet((200, 100))]
    assert holds(zones[0], near)  # the nearest first
