"""A panel that lets what lies under it show through while it is in the way (D105)."""

from graphkit_core import see_through as T
from graphkit_core.screen_map import NODE, PANEL, Part, picture
from graphkit_core.space import Rect

ROOM = Rect(0, 0, 2560, 1400)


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
