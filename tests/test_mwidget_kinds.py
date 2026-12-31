"""The kinds of component, each described once and built on another as "as X, but" (D88, D89)."""

import pytest

from graphkit_core import presence as P
from graphkit_core.components import DescribeError, Description, read
from graphkit_core.components import words as W
from graphkit_core.mwidget.kinds import (
    COMPONENT_KINDS,
    Kind,
    described,
    line,
    opening_as,
    traits,
)
from graphkit_core.mwidget.spec import SHAPES, SpecError, implied, load_spec


def test_every_kind_can_be_described_and_every_shape_is_one():
    for name, kind in COMPONENT_KINDS.items():
        assert isinstance(described(name), Description) and kind.says
        assert line(name)[0] == name
    assert set(SHAPES) <= set(COMPONENT_KINDS)
    assert implied("card", "top-left") == described("card", at="top-left")


def test_one_built_on_another_says_only_what_differs():
    card, asked, talk = (described(x) for x in ("card", "asked card", "talk card"))
    assert line("talk card") == ("talk card", "asked card", "card")
    assert asked.opens_on == ("key", "press", "script") == talk.opens_on
    assert asked.goes_back_after == card.goes_back_after == talk.goes_back_after
    assert "goes_back_after" not in COMPONENT_KINDS["talk card"].but  # inherited, not repeated
    for kind in COMPONENT_KINDS.values():
        base = described(kind.of) if kind.of else Description()
        same = [k for k, v in kind.but.items() if getattr(base, k) == v]
        assert not same, (kind.name, same)
    with pytest.raises(ValueError, match="colour"):
        Kind("x", "a thing", {"colour": "red"})


def test_a_card_opens_and_goes_back_as_it_is_described():
    """The same as the traits written by hand until D89."""
    tool = P.TYPES["tool"]
    assert traits(described("card")) == tool
    asked = P.Traits(
        frozenset({P.GUIDE, P.KEY, P.CLICK}),
        tool.opens,
        tool.recedes_after,
        tool.held_by | {P.POINTER},
    )
    assert traits(described("asked card")) == traits(described("talk card")) == asked
    stays = read({"goes_back_after": 4, "opens_on": ["press"]}, described("card"))
    assert traits(stays).recedes_after == 4 and traits(stays).wakes_by == {P.CLICK}
    wide = opening_as(described("cursor card"), "asked card")
    assert traits(wide) == asked and wide.least == described("cursor card").least


def test_a_spec_may_name_the_kind_it_differs_from(tmp_path):
    path = tmp_path / "x.yaml"
    path.write_text(
        "id: x\nplace: top-left\n"
        "describes: {as: asked card, goes_back_after: 3, holds_work: true}\n"
    )
    d = load_spec(path).description
    assert d == described("asked card", at="top-left", goes_back_after=3.0, holds_work=True)
    path.write_text("id: x\ndescribes: {as: talk card}\n")
    assert load_spec(path).description.at == "bottom-right"  # no place of its own: the kind's
    path.write_text("id: x\ndescribes: {as: no such}\n")
    with pytest.raises(SpecError, match="x.yaml: describes: as: 'no such' is not one of card"):
        load_spec(path)
    with pytest.raises(DescribeError, match="as: not a word"):
        read({"as": "card"})  # only a spec knows the kinds
    assert W.FULL in described("card").shows


def test_what_floats_over_the_work_and_what_folds_out_of_another_are_kinds():
    """Each "as X, but" (D105 to D107): a panel that floats for a while, and a fold-out beside
    what it belongs to."""
    from graphkit_core.see_through import LEAVES, RESTS

    floats, fold = described("floating panel"), described("fold-out")
    assert line("floating panel") == ("floating panel", "panel")
    assert line("fold-out") == ("fold-out", "card")
    assert floats.shows == (W.HIDDEN, W.STRIP, W.OPEN) and floats.starts == W.STRIP
    assert floats.stands == (W.FLOATING,) and floats.in_the_way == W.SHOWS_BEHIND
    assert W.ON_POINTER in floats.opens_on and floats.opens_after_resting == RESTS
    assert floats.not_resting_on == ("buttons",) and floats.goes_back_after == LEAVES
    assert floats.takes == (W.SHOW, W.PLACE, W.ZOOM_TO, W.SHOW_THROUGH)
    assert floats.tells == (W.ASKED, W.OPENED, W.CLOSED)
    assert fold.shows == (W.HIDDEN, W.OPEN) and fold.starts == W.HIDDEN and fold.at == "beside"
    assert W.ON_POINTER not in fold.opens_on and fold.goes_back_after is None
    assert fold.takes == described("card").takes == (W.SHOW,)
