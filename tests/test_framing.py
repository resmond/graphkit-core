"""Framing (D62): which frame the view goes to next."""

import pytest

from graphkit_core.model import Rect, frame, reading_floor

VIEW = (1600.0, 1000.0)
CURSOR = Rect(0, 0, 400, 250)
PHANTOMS = [Rect(500, 0, 200, 120), Rect(500, 150, 200, 120)]


def test_only_pans_when_it_fits_at_the_zoom_now():
    f = frame(VIEW, 0.8, CURSOR, PHANTOMS)
    assert (f.held, f.zoom, f.panned_only) == ("should", 0.8, True)


def test_zooms_out_to_hold_the_other_rich_cards_when_readable():
    far = Rect(1500, 0, 400, 250)
    f = frame(VIEW, 1.0, CURSOR, PHANTOMS, [far])
    assert f.held == "should" and 0.55 <= f.zoom < 1.0


def test_lets_the_other_rich_cards_go_when_unreadable():
    very_far = Rect(6000, 3000, 400, 250)
    f = frame(VIEW, 1.0, CURSOR, PHANTOMS, [very_far])
    assert f.held == "must" and f.zoom >= 0.55


def test_the_cursor_wins_last_and_keeps_the_zoom():
    huge_phantoms = [Rect(0, 0, 9000, 9000)]
    f = frame(VIEW, 0.9, CURSOR, huge_phantoms)
    assert (f.held, f.zoom) == ("cursor", 0.9)
    assert f.centre == CURSOR.centre


def test_never_past_the_ceiling():
    tiny = Rect(0, 0, 10, 10)
    f = frame(VIEW, 2.0, tiny)
    assert f.zoom <= 1.1


def test_never_below_the_floor_when_the_cursor_wins():
    f = frame(VIEW, 0.2, CURSOR, [Rect(0, 0, 9000, 9000)], floor=0.55)
    assert f.zoom >= 0.55


def test_whole_frames_everything():
    f = frame(VIEW, 1.0, CURSOR, whole=Rect(-2000, -2000, 8000, 5000))
    assert f.held == "whole" and f.zoom < 0.55


def test_reading_floor():
    assert reading_floor(9.5) == pytest.approx(9 / 9.5)


def test_rect_union_and_growth():
    r = Rect(0, 0, 10, 10).united(Rect(20, 5, 10, 10))
    assert (r.x, r.y, r.width, r.height) == (0, 0, 30, 15)
    assert Rect(0, 0, 10, 10).grown(2).width == 14
