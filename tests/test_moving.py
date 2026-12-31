"""How the box moves, what a person chooses, and a panel that lets things show through (D105)."""

import pytest

from graphkit_core import moving as W
from graphkit_core import see_through as T
from graphkit_core.avatar import (
    ACROSS,
    ARROW,
    BALL,
    BRACKET,
    DOWN,
    END,
    KINDS,
    SIZE,
    Also,
    end_for,
    fold,
    gaps,
    snuggle,
    stand,
)
from graphkit_core.options import Choices
from graphkit_core.screen_map import (
    AREA,
    BUTTON,
    IN_USE,
    KEPT,
    NODE,
    PANEL,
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
    choices = Choices((W.PACE, W.WAY), {"pace": "2", "way": "by train"})
    choices.watch(told.append)
    assert choices.all() == {"pace": "2", "way": W.WAY.first}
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


# ---- in rounds, on the spot (D106) ----
def said(choices, name="pace"):
    return [k for k, _ in choices.offered(name)]


def test_the_pick_becomes_the_middle_and_then_the_others_come_nearer():
    choices = Choices((W.PACE, W.WAY))
    assert said(choices) == ["0.3", "0.45", "0.75"]
    choices.pick("pace", "1.5")
    choices.next_round("pace")
    assert said(choices) == ["1", "1.5", "2"]
    choices.pick("pace", "2")
    assert said(choices) == ["1", "1.5", "2"]  # nothing moves under the hand
    assert choices.next_round("pace") and said(choices) == ["1.5", "2", "3"]
    assert choices.next_round("pace") and said(choices) == ["1.75", "2", "2.5"]
    assert not choices.next_round("pace")
    choices.pick("pace", "4")  # from elsewhere
    assert said(choices) == ["1.75", "2", "2.5", "4"]
    assert choices.next_round("pace") and said(choices) == ["3", "4"]  # there is no more above
    assert not choices.next_round("way") and len(said(choices, "way")) == 4


def test_two_picks_are_shown_one_after_the_other_and_nothing_is_picked_by_that():
    told, choices = [], Choices((W.PACE,))
    choices.watch(told.append)
    assert choices.before("pace") is None
    choices.pick("pace", "1")
    assert choices.before("pace") == "0.45"
    choices.show("pace", "0.45")
    assert choices.now("pace") == "0.45" and choices.all() == {"pace": "1"}
    choices.show("pace", None)
    assert choices.now("pace") == "1" and told == ["pace"] * 3


def test_a_settled_one_makes_room_for_the_next_and_that_is_kept():
    names = ["pace", "down", "end"]
    choices = Choices((W.PACE, DOWN, END))
    assert choices.open(names) == ("pace", "down")
    choices.settle("pace")
    assert choices.open(names) == ("down", "end")
    later = Choices((W.PACE, DOWN, END), choices.kept())
    assert later.open(names) == ("down", "end")
    for name in names[1:]:
        later.settle(name)
    assert later.open(names) == ()
    later.again(names)
    assert later.open(names) == ("pace", "down")


def test_a_line_ends_as_its_target_needs():
    box, row, wall = Rect(0, 0, 120, 60), Rect(0, 0, 400, 30), Rect(0, 0, 900, 600)
    assert [end_for(box, False), end_for(row, False), end_for(wall, True)] == [
        ARROW,
        BRACKET,
        BALL,
    ]
    assert end_for(row, False, ARROW) == ARROW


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


def test_the_small_form_begins_as_it_was_with_one_to_each_side():
    assert [k for k, _ in Choices((SIZE,)).offered(SIZE.name)] == ["0.8", "1", "1.3"]
    assert [k for k, _ in Choices((ACROSS,)).offered("across")] == ["1", "1.5", "2"]
    assert [k for k, _ in Choices((DOWN,)).offered("down")] == ["0.25", "0.75", "1.25"]


def test_a_label_has_a_check_box_only_where_it_is_needed():
    kinds = [Also("x", "x", k).ticks for k in KINDS]
    assert kinds == [False, False, True]
    assert Also("x", "x", tick=True).ticks and not Also("x", "x", KINDS[2], False).ticks


def test_a_label_does_not_lie_on_its_own_target():
    row, box = Rect(21, 1205, 470, 32), Rect(98, 962, 360, 256)
    (at,) = snuggle(box, [((207, 34), row)], ScreenMap(ROOM), None, gaps=(28,))
    assert not shared(at, row) and not shared(at, box)


def test_where_a_panel_opens_is_left_free_but_not_at_any_price():
    target = Rect(300, 200, 90, 40)
    first = stand(picture(ROOM, [], Part(target, BUTTON)), (400, 200)).at
    kept = Part(first, KEPT)
    assert not shared(stand(picture(ROOM, [kept], Part(target, BUTTON)), (400, 200)).at, first)
    everywhere = [Part(ROOM, KEPT), Part(Rect(900, 0, 1660, 1400), IN_USE)]
    there = stand(picture(ROOM, everywhere, Part(target, BUTTON)), (400, 200)).at
    assert not shared(there, everywhere[1].at)


def test_the_bubble_slides_along_the_box_where_no_corner_is_free():
    box, panel = Rect(9, 165, 194, 72), Part(Rect(168, 412, 82, 175), IN_USE)
    at = fold(box, (320, 343), picture(ROOM, [panel]), None)
    assert holds(ROOM, at) and not shared(at, panel.at) and not shared(at, box)
