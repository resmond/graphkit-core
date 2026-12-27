"""What a component declares (D88): the ``describes`` block of an MWidget spec, what a spec
without it gets, and the errors that name the file and the word."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from graphkit_core.components import DescribeError, Description, read
from graphkit_core.components import words as W
from graphkit_core.mwidget import SpecError, load_spec
from graphkit_core.mwidget.spec import implied

APP_SPECS = Path(__file__).parents[2] / "qt-graphkit-app/src/qt_graphkit_app/mwidgets"
TALK = """\
id: talk-panel
title: Talk panel
shape: card
place: bottom-right
tears: false
items:
  - {key: speaking, label: Speaking, kind: part, look: line}
  - {key: pin, label: Pin, kind: part}
"""
BLOCK = """\
describes:
  role: region
  holds_work: false
  wants_room: false
  shows: [strip, open, full]
  starts: strip
  stands: [floating]
  at: bottom-right
  size: {least: [18, 3], wished: [32, 12]}
  bands: {amount: {none: 0, few: 4, many: 12}}
  opens_on: [key, press, script]
  goes_back_after: 1.5
  lets_go: when the work moves on
  details: [graph]
  owns: []
  takes: [show, place, size, set focus]
  tells: [opened, closed, moved, resized, got the focus]
"""


def spec(tmp_path, text: str):
    p = tmp_path / "talk-panel.yaml"
    p.write_text(text)
    return load_spec(p)


def test_a_spec_says_what_the_engine_reads_about_it(tmp_path):
    d = spec(tmp_path, TALK + BLOCK).description
    assert (d.role, d.holds_work, d.wants_room) == ("region", False, False)
    assert (d.shows, d.starts) == ((W.STRIP, W.OPEN, W.FULL), W.STRIP)
    assert (d.stands, d.at) == ((W.FLOATING,), "bottom-right")
    assert (d.least, d.wished) == ((18, 3), (32, 12))
    assert (d.opens_on, d.goes_back_after, d.lets_go) == (("key", "press", "script"), 1.5, True)
    assert (d.details, d.owns) == (("graph",), ())
    assert d.takes == ("show", "place", "size", "set focus")
    assert d.tells == ("opened", "closed", "moved", "resized", "got the focus")


def test_a_spec_without_the_block_gets_what_its_shape_implies(tmp_path):
    s = spec(tmp_path, TALK)
    assert s.describes is None and s.description == implied("card", "bottom-right")
    card = s.description
    assert card.shows == (W.HIDDEN, W.STRIP, W.OPEN, W.FULL) and card.starts == W.STRIP
    assert card.stands == (W.FLOATING,) and card.at == "bottom-right"
    assert card.opens_on == ("pointer", "key", "script") and card.goes_back_after == 1.5
    assert not card.holds_work and not card.tells  # nothing says so today
    assert card.takes == (W.SHOW,)  # the one door (D89)
    bar, menu = implied("bar", "bottom"), implied("menu")
    assert (bar.role, bar.shows, bar.stands, bar.at) == (
        "toolbar",
        (W.OPEN,),
        (W.DOCKED,),
        "bottom",
    )
    assert (menu.role, menu.shows, menu.starts) == ("menubar", (W.OPEN,), W.OPEN)


def test_a_block_says_only_where_the_component_differs(tmp_path):
    d = spec(tmp_path, TALK + "describes: {holds_work: true, opens_on: [key, press]}\n").description
    assert d.holds_work and d.opens_on == ("key", "press")
    assert d.shows == implied("card").shows and d.goes_back_after == 1.5  # as a card's
    d = spec(tmp_path, TALK + "describes: {shows: [open, full]}\n").description
    assert d.starts == ""  # a card starts as its label, which this one has not


@pytest.mark.parametrize(
    "block, word",
    [
        ("{holds work: true}", "holds work: not a word"),
        ("{role: panel}", "role: 'panel'"),
        ("{shows: [open, strip]}", "shows: ['open', 'strip'] names its levels once, lowest first"),
        ("{shows: [strip, wide]}", "shows: ['wide']"),
        ("{shows: []}", "shows: []"),
        ("{starts: full, shows: [strip, open]}", "starts: 'full'"),
        ("{stands: [pinned]}", "stands: ['pinned']"),
        ("{stands: docked}", "stands: a list of words"),
        ("{holds_work: 1}", "holds_work: true or false"),
        ("{size: {least: [18]}}", "size: least: [characters, lines]"),
        ("{size: {least: [18, 3.5]}}", "size: least: two whole numbers"),
        ("{size: {least: [18, 3], wished: [10, 12]}}", "size: wished is smaller than least"),
        ("{size: {most: [1, 1]}}", "size: least and wished"),
        ("{bands: {room: {tight: 3}}}", "bands: room follows from"),
        ("{bands: {amount: {overflow: 3}}}", "bands: amount: ['overflow']"),
        ("{bands: {amount: {few: 9, many: 3}}}", "bands: amount: each band ends above"),
        ("{opens_on: [hover]}", "opens_on: ['hover']"),
        ("{goes_back_after: soon}", "goes_back_after: seconds"),
        ("{lets_go: never}", "lets_go: 'when the work moves on'"),
        ("{takes: [open]}", "takes: ['open']"),
        ("{tells: [clicked]}", "tells: ['clicked']"),
        ("[region]", "describes: a block of words"),
    ],
)
def test_a_bad_block_names_the_file_and_the_word(tmp_path, block, word):
    with pytest.raises(SpecError) as err:
        spec(tmp_path, TALK + f"describes: {block}\n")
    assert f"talk-panel.yaml: describes: {word}" in str(err.value)


def test_the_levels_a_component_goes_to():
    plan = Description(shows=(W.STRIP, W.OPEN))
    note = Description(shows=(W.HIDDEN, W.OPEN))
    kept = Description(shows=(W.HIDDEN, W.AWAY, W.SMALL, W.OPEN))
    board = Description(shows=(W.OPEN,))
    assert (plan.lowest, plan.standing_low, plan.closed) == (W.STRIP, W.STRIP, W.STRIP)
    assert (note.lowest, note.standing_low, note.closed) == (W.HIDDEN, W.OPEN, W.HIDDEN)
    assert (kept.standing_low, kept.closed) == (W.SMALL, W.SMALL)  # away is out of sight too
    assert (board.standing_low, board.closed) == (W.OPEN, W.OPEN)
    assert plan.nearest(W.FULL) == W.OPEN and plan.nearest(W.HIDDEN) == W.STRIP
    assert note.nearest(W.STRIP) == W.HIDDEN and kept.nearest(W.STRIP) == W.AWAY


def test_room_is_worked_out_from_the_least_and_the_wished_size():
    console = Description(least=(0, 4), wished=(0, 12))  # lines only: any width will do
    assert [console.room((80, n)) for n in (3, 4, 11, 12, 30)] == [
        W.NONE, W.TIGHT, W.TIGHT, W.ENOUGH, W.SPARE,
    ]  # fmt: skip
    both = Description(least=(18, 3), wished=(32, 12))
    assert both.room((17, 12)) == W.NONE and both.room((32, 5)) == W.TIGHT
    assert both.room((32, 12)) == W.ENOUGH and both.room((40, 12)) == W.ENOUGH
    assert both.room((40, 20)) == W.SPARE
    assert Description().room((1, 1)) == W.ENOUGH  # it asks for nothing
    assert both.pixels((8, 17.5)) == ((144, 52), (256, 210))


def test_a_band_ends_where_the_component_says():
    d = read({"bands": {"amount": {"none": 0, "few": 4, "many": 12}, "covered": {"partly": 0.3}}})
    assert [d.band(W.AMOUNT, n) for n in (0, 1, 4, 5, 12, 13)] == [
        "none", "few", "few", "many", "many", "overflow",
    ]  # fmt: skip
    assert [d.band(W.COVERED, n) for n in (0.0, 0.3, 0.31)] == ["partly", "partly", "mostly"]
    with pytest.raises(DescribeError, match="bands: nothing says where pointer ends"):
        d.band(W.POINTER, 12)


@pytest.mark.skipif(not APP_SPECS.is_dir(), reason="qt-graphkit-app is not checked out beside")
def test_every_spec_file_of_the_app_loads_with_the_block_and_without_it(tmp_path):
    files = sorted(APP_SPECS.glob("*.yaml"))
    assert len(files) >= 9
    for f in files:
        plain = load_spec(f)
        assert plain.description == implied(plain.shape, plain.place)
        raw = yaml.safe_load(f.read_text())
        raw["describes"] = {"holds_work": True, "size": {"least": [18, 3]}, "takes": ["show"]}
        with_block = tmp_path / f.name
        with_block.write_text(yaml.safe_dump(raw, sort_keys=False))
        s = load_spec(with_block)
        assert (s.id, s.items) == (plain.id, plain.items)
        d = s.description
        assert d.holds_work and d.least == (18, 3) and d.takes == ("show",)
        assert d.shows == plain.description.shows  # the rest as its shape implies
