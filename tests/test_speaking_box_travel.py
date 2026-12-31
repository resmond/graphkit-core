"""How the speaking box goes from one place to the next: its pace and its way (D105)."""

import pytest

from graphkit_core.screen_map import area
from graphkit_core.space import Rect
from graphkit_core.speaking_box import travel as W
from graphkit_core.speaking_box.settings import WAY


def test_it_goes_at_one_speed_between_a_short_start_and_a_short_stop():
    at = [W.steady(i / 1000) for i in range(1001)]
    steps = [b - a for a, b in zip(at, at[1:], strict=False)]
    assert at[0] == 0 and at[-1] == pytest.approx(1) and min(steps) >= 0
    assert max(steps) == pytest.approx(0.001 / (1 - W.RAMP))  # a quarter over its average


@pytest.mark.parametrize("name", list(W.PACES))
def test_its_top_speed_is_limited_and_a_slower_pace_takes_longer(name):
    pace = W.PACES[name]
    for far in (100, 1500, 2800):
        took = W.seconds(far, 2900, 1.44, 96, pace, W.SMALL)
        assert far / took / (1 - W.RAMP) <= pace.fastest * 96 + 0.001
        assert took >= 1.44 * pace.longer
        # in the other ways the line comes out after it: that takes its share of the time
        for way in (W.GLIDE, W.AHEAD):
            longer = W.seconds(far, 2900, 1.44, 96, pace, way)
            assert longer * (1 - W.COMES_OUT) == pytest.approx(took)
    order = [W.seconds(1500, 2900, 1.44, 96, p, W.GLIDE) for p in W.PACES.values()]
    assert order == sorted(order)
    assert W.seconds(100, 2900, 1.44, 96, pace, W.FADE) == W.seconds(
        2800, 2900, 1.44, 96, pace, W.FADE
    )


def test_each_way_begins_here_and_ends_there():
    for way, _ in WAY.options:
        first, last = W.course(way, 0.0), W.course(way, 1.0)
        assert (first.moved, first.seen) == (0, 1) and (last.moved, last.seen) == (1, 1)
    middle = W.course(W.FADE, 0.5 * (1 - W.COMES_OUT))
    assert middle.moved == 1 and middle.seen == 0
    assert W.course(W.GLIDE, 0.5).reach is None


@pytest.mark.parametrize("way", [W.GLIDE, W.AHEAD, W.FADE])
def test_no_line_is_seen_while_it_moves_and_it_comes_out_once_the_box_stands(way):
    goes = 1 - W.COMES_OUT
    on_the_way = [W.course(way, goes * i / 100) for i in range(100)]
    assert all(c.reach is None for c in on_the_way)  # only the target is lit
    assert [c.moved for c in on_the_way] == sorted(c.moved for c in on_the_way)
    standing = [W.course(way, goes + W.COMES_OUT * i / 100) for i in range(101)]
    assert all((c.moved, c.seen) == (1, 1) for c in standing)  # it stands where it will stay
    reach = [c.reach for c in standing]
    assert reach[0] == 0 and reach[-1] == pytest.approx(1) and reach == sorted(reach)


def test_line_first_goes_as_a_glide_does_and_a_small_box_has_its_line_on_arrival():
    for i in range(101):
        assert W.course(W.AHEAD, i / 100) == W.course(W.GLIDE, i / 100)
        assert W.course(W.SMALL, i / 100).reach is None
    assert W.course(W.SMALL, 1.0).moved == pytest.approx(1)


def test_a_long_way_takes_longer():
    short, long = (W.glide_seconds(way, 3000, 0.45) for way in (100, 3000))
    assert 0.45 < short < 0.5 and long == pytest.approx(0.45 * W.SLOWEST)
    assert area(Rect(0, 0, -1, 5)) == 0
