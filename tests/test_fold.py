"""Lists that fold to one line once something is picked."""

from graphkit_core.fold import Levels, change_title, lens_title, member_title


def test_picking_folds_a_level_and_opens_the_next():
    v = Levels(["lens", "member"])
    assert v.open == "lens"
    v.press("member")
    v.done("lens")
    assert v.open == "lens"  # nothing picked: it stays open, and nothing behind it opens
    v.put("lens", True)
    assert v.open == "lens"  # an arrow key on its way through the list folds nothing
    v.done("lens")
    assert v.open == "member"
    v.put("member", True)
    v.done("member")
    assert v.open is None  # the page has the room


def test_a_title_opens_its_level_and_folds_the_other():
    v = Levels(["lens", "member"])
    v.put("lens", True)
    v.put("member", True)
    v.done("lens")
    assert v.open is None and not v.back()
    v.press("member")
    v.press("lens")
    assert v.open == "lens"
    assert v.back() and v.open is None
    v.press("lens")
    v.put("member", False)  # another lens: its members are new
    assert v.open == "lens"
    v.press("lens")
    assert v.open == "member"
    v.put("lens", False)
    assert v.open == "lens"


def test_the_level_opens_when_its_pick_is_gone():
    v = Levels(["change"])
    v.put("change", True)
    v.done("change")
    assert v.open is None
    v.put("change", False)
    assert v.open == "change"


def test_titles_hide_neither_filter_nor_number_nor_state():
    assert lens_title(["To review"], 46, 5).words == "Lens  To review  46"
    assert lens_title(["a", "b", "c"], 9, 5, "any").words == "Lens  3 lenses, any of them  9"
    assert lens_title([], 0, 5).words == "Lens  none picked  5 to pick from"
    assert member_title("App::f", "unreviewed", 11, 46).words == (
        "Member  App::f  unreviewed  12 of 46"
    )
    some = member_title("f", "", 0, 4, "accepted", "most doubtful first").words
    assert some == "Member  f  1 of 4  only accepted  most doubtful first"
    assert member_title("", "", -1, 3, "rejected").words == (
        "Member  none picked  3 listed  only rejected"
    )
    assert change_title("", 1).words == "Change  none picked  1 change"
    assert change_title("Say more", 2).words == "Change  Say more  2 listed"
    assert change_title("Say more", 2).sentence and not member_title("f", "", 0, 1).sentence
