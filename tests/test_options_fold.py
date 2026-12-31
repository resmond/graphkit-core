"""Where a fold-out stands beside what it belongs to (D105 to D108)."""

from graphkit_core.options.fold import fold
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
