"""Where a fold-out stands beside what it belongs to (D105 to D108)."""

from graphkit_core.options.fold import GAP, fold
from graphkit_core.screen_map import BUTTON, IN_USE, Part, holds, picture, shared
from graphkit_core.space import Rect
from graphkit_core.speaking_box.lines import line
from graphkit_core.speaking_box.referred import snuggle
from graphkit_core.speaking_box.stand import covering

ROOM = Rect(0, 0, 2560, 1400)


def test_the_bubble_folds_out_beside_the_box_and_labels_keep_off_it():
    target = Rect(900, 700, 160, 60)
    screen, box = picture(ROOM, [], Part(target, BUTTON)), Rect(500, 400, 300, 200)
    way = line(box, target)  # the box's own line to its target: the options keep off it
    at = fold(box, (240, 180), ROOM, lambda r: covering(r, screen), lines=[way])
    assert holds(ROOM, at) and not shared(at, box) and not shared(at, target)
    assert at.y == box.y or at.x == box.x or at.y + at.height == 600 or at.x + at.width == 800
    label, far = snuggle(
        box, [((120, 30), target), ((90, 30), target)], screen, None, gaps=(4, 28), taken=(at,)
    )
    assert not shared(label, at) and not shared(far, at) and not shared(label, far)
    off = max(box.x - far.x - 90, far.x - 800, box.y - far.y - 30, far.y - 600)
    assert off >= 4


def test_the_bubble_slides_along_the_box_where_no_corner_is_free():
    box, panel = Rect(9, 165, 194, 72), Part(Rect(168, 412, 82, 175), IN_USE)
    screen = picture(ROOM, [panel])
    at = fold(box, (320, 343), ROOM, lambda r: covering(r, screen))
    assert holds(ROOM, at) and not shared(at, panel.at) and not shared(at, box)


def test_it_stands_below_the_box_then_beside_it_and_above_it_only_at_the_last():
    """The owner, in the live review of 2026-12-31: not above the box."""
    free = picture(ROOM, [])

    def at(box, taken=(), parts=()):
        screen = picture(ROOM, list(parts)) if parts else free
        return fold(box, (240, 120), ROOM, lambda r: covering(r, screen), taken)

    box = Rect(900, 500, 300, 200)
    assert at(box) == Rect(900, 700 + GAP, 240, 120)  # below, at its left end
    left = Rect(880, 700 + GAP, 60, 60)  # a label has that place: at its right end
    assert at(box, [left]) == Rect(960, 700 + GAP, 240, 120)
    low = Rect(900, 1150, 300, 200)  # no room below in the window: beside, level with its bottom
    assert at(low) == Rect(1200 + GAP, 1230, 240, 120)
    meant = Part(Rect(850, 705, 400, 200), IN_USE)  # below lies what is in use: beside as well
    beside = at(box, parts=[meant])
    assert beside.x >= 1200 + GAP or beside.x + 240 <= 900 - GAP
    assert beside.y >= box.y  # and not higher than the box
    wide = Rect(0, 1150, 2560, 200)  # as wide as the window, at its bottom: only above is left
    assert at(wide).y + 120 <= wide.y
