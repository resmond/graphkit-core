"""How the box moves, what a person chooses, and a panel that lets things show through (D105)."""

import pytest

from graphkit_core import moving as W
from graphkit_core import see_through as T
from graphkit_core.avatar import fold, snuggle, stand
from graphkit_core.options import Choices
from graphkit_core.screen_map import (
    AREA,
    BUTTON,
    NODE,
    PANEL,
    Part,
    ScreenMap,
    apart,
    around_all,
    holds,
    picture,
    shared,
)
from graphkit_core.space import Rect

ROOM = Rect(0, 0, 2560, 1400)


def test_it_goes_at_one_speed_between_a_short_start_and_a_short_stop():
    at = [W.steady(i / 1000) for i in range(1001)]
    steps = [b - a for a, b in zip(at, at[1:], strict=False)]
    assert at[0] == 0 and at[-1] == pytest.approx(1) and min(steps) >= 0
    assert max(steps) == pytest.approx(0.001 / (1 - W.RAMP))  # a quarter over its average


@pytest.mark.parametrize("name", list(W.PACES))
def test_its_top_speed_is_limited_and_a_slower_pace_takes_longer(name):
    pace = W.PACES[name]
    for far in (100, 1500, 2800):
        took = W.seconds(far, 2900, 1.44, 96, pace, W.GLIDE)
        assert far / took / (1 - W.RAMP) <= pace.fastest * 96 + 0.001
        assert took >= 1.44 * pace.longer
    order = [W.seconds(1500, 2900, 1.44, 96, p, W.GLIDE) for p in W.PACES.values()]
    assert order == sorted(order)
    assert W.seconds(100, 2900, 1.44, 96, pace, W.FADE) == W.seconds(
        2800, 2900, 1.44, 96, pace, W.FADE
    )


def test_each_way_begins_here_and_ends_there():
    for way, _ in W.WAY.options:
        first, last = W.course(way, 0.0), W.course(way, 1.0)
        assert (first.moved, first.seen) == (0, 1) and (last.moved, last.seen) == (1, 1)
    ahead = W.course(W.AHEAD, 0.2)
    assert ahead.moved == 0 and 0 < ahead.reach < 1 and W.course(W.AHEAD, 0.6).reach == 1
    middle = W.course(W.FADE, 0.5)
    assert middle.moved == 1 and middle.seen == 0
    assert W.course(W.GLIDE, 0.5).reach is None


def test_choices_keep_what_was_picked_and_tell_it():
    told = []
    choices = Choices((W.PACE, W.WAY), {"pace": "calm", "way": "by train"})
    choices.watch(told.append)
    assert choices.all() == {"pace": "calm", "way": W.WAY.first}
    choices.pick("way", W.FADE)
    choices.pick("way", W.FADE)
    assert choices.now("way") == W.FADE and told == ["way"]
    with pytest.raises(ValueError, match="no option"):
        choices.pick("pace", "fast")


def test_a_panel_in_the_way_is_see_through_until_the_mouse_rests_on_it():
    panel = T.SeeThrough()
    assert not panel.follow(False, None, 0) and panel.follow(True, None, 1)
    assert panel.follow(True, (50, 50), 2)
    assert panel.follow(True, (250, 50), 2.3) and panel.follow(True, (400, 60), 2.6)  # it passes
    assert not panel.follow(True, (402, 60), 2.6 + T.RESTS)
    assert not panel.follow(True, (90, 10), 3.5)  # now they work in it
    assert not panel.follow(True, None, 4) and not panel.follow(True, None, 4.5)
    assert panel.follow(True, None, 4.01 + T.LEAVES)


def test_it_does_not_go_from_under_a_hand():
    panel = T.SeeThrough()
    panel.follow(False, (5, 5), 0)
    assert not panel.follow(True, (5, 5), 0.1)
    panel.follow(True, None, 0.2)
    assert panel.follow(True, None, 2)


def test_what_is_in_the_way():
    node, panel = Part(Rect(100, 100, 100, 40), NODE), Part(Rect(0, 0, 900, 900), PANEL)
    screen = picture(ROOM, [node, panel])
    assert T.in_the_way(Rect(180, 120, 700, 300), screen)
    assert not T.in_the_way(Rect(300, 300, 400, 200), screen)


def test_all_the_nodes_are_pointed_at_from_outside_until_they_fill_the_view():
    whole = Part(Rect(600, 500, 1200, 300), AREA)
    assert not picture(ROOM, [], whole).large
    assert picture(ROOM, [], Part(Rect(20, 20, 2500, 1300), AREA)).large


def test_the_bubble_folds_out_beside_the_box_and_labels_keep_off_it():
    target = Rect(900, 700, 160, 60)
    screen, box = picture(ROOM, [], Part(target, BUTTON)), Rect(500, 400, 300, 200)
    at = fold(box, (240, 180), screen, (800, 600))
    assert holds(ROOM, at) and not shared(at, box) and not shared(at, target)
    assert at.y == box.y or at.x == box.x or at.y + at.height == 600 or at.x + at.width == 800
    label, far = snuggle(
        box, [((120, 30), target), ((90, 30), target)], screen, None, gaps=(4, 28), taken=(at,)
    )
    assert not shared(label, at) and not shared(far, at) and not shared(label, far)
    off = max(box.x - far.x - 90, far.x - 800, box.y - far.y - 30, far.y - 600)
    assert off >= 4


def test_with_no_focus_the_box_goes_toward_what_is_meant():
    near = Rect(1900, 1000, 300, 200)
    zones = [z.at for z in ScreenMap(ROOM, (), toward=near).quiet((200, 100))]
    assert holds(zones[0], near)  # the nearest first


def test_equal_targets_have_the_box_near_them_in_the_panel_they_are_in():
    graph, side = Rect(300, 0, 1700, 1000), Rect(0, 0, 300, 1000)
    nodes = [Rect(800, 400, 80, 40), Rect(1100, 500, 80, 40)]
    parts = [Part(graph, PANEL), Part(side, PANEL), *(Part(n, NODE) for n in nodes)]
    screen = picture(Rect(0, 0, 2000, 1000), parts, None, nodes, toward=around_all(nodes))
    at = stand(screen, (300, 200)).at
    assert holds(graph, at) and not any(shared(at, n) for n in nodes)
    assert apart(at, around_all(nodes)) < 2.5 * screen.inch
