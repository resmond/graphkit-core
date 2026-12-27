"""Where a card stands, when a pick is done, and what a desk's op led to: rules the widgets draw."""

from graphkit_core.components import words as W
from graphkit_core.components.events import Event
from graphkit_core.fold import Picking, Title, cut_front, laid_out
from graphkit_core.mwidget import Desk, placing
from graphkit_core.mwidget.desk import Turning
from graphkit_core.mwidget.telling import events, shown
from graphkit_core.space import Attention
from graphkit_core.stage import LONGEST, Path

ROOM = (10, 20, 500, 400)


def test_what_is_placed_stays_inside_its_room():
    assert placing.inside((600, 0), (100, 50), ROOM) == (410, 20)
    assert placing.inside((0, 900), (900, 900), ROOM) == (10, 20)  # too large: its corner shows
    for share in ((0, 0), (0.5, 0.25), (1, 1)):
        at = placing.at_share(share, (100, 100), ROOM)
        assert placing.share_at(at, (100, 100), ROOM) == share
    assert placing.at_share((1, 1), (900, 900), ROOM) == (10, 20)
    assert placing.share_at((900, -5), (100, 100), ROOM) == (1.0, 0.0)


def test_a_body_opens_over_its_label_towards_the_middle_and_off_it_where_there_is_room():
    middle, size = (260, 220), (200, 150)
    assert placing.over_label((10, 20, 60, 20), size, ROOM, middle) == (10, 20)
    assert placing.over_label((450, 400, 60, 20), size, ROOM, middle) == (310, 270)
    label = (450, 400, 60, 20)
    assert placing.off_label((310, 270, 200, 150), label, ROOM) == (310, 246)
    assert placing.off_label((10, 20, 200, 150), (10, 20, 60, 20), ROOM) == (10, 44)
    assert placing.off_label((10, 20, 200, 390), (10, 200, 60, 20), ROOM) == (10, 20)
    assert placing.off_label((10, 20, 200, 150), (10, 300, 60, 20), ROOM) == (10, 20)
    assert not placing.overlap((0, 0, 10, 10), (0, 0, 0, 0))


def test_a_body_is_never_smaller_than_it_has_been_until_it_starts_over():
    largest = placing.Largest()
    assert largest.fit((200, 100), (220, 20), (400, 300)) == (220, 100)
    assert largest.fit((100, 350), (220, 20), (400, 300)) == (220, 300)
    assert largest.fit((100, 50), (220, 20), (400, 900)) == (220, 350)
    largest.again()
    assert largest.fit((100, 50), (0, 0), (400, 900)) == (100, 50)


def test_a_pick_waits_for_the_persons_hand():
    p = Picking()
    assert p.left(False, True) == ""  # nobody is picking
    p.reach("lens")
    assert p.left(True, True) == p.WAIT and p.left(False, False) == ""
    assert p.left(False, True) == p.DONE
    p.over()
    assert p.at == "" and not p.too_soon(5.0, 0.4)
    p.turned(5.0)
    assert p.too_soon(5.3, 0.4) and not p.too_soon(5.5, 0.4)


def test_a_titles_name_gives_way_at_its_front():
    assert cut_front("abcdef", 6, len) == "abcdef" and cut_front("abcdef", 4, len) == "…def"
    assert cut_front("abcdef", 1, len) == "…" and cut_front("abcdef", 0, len) == ""
    title = Title("Member", "App::Document", ("new", "1 of 2"))
    parts = laid_out(title, "▾", 44, len, len, gap=2, edge=1)
    texts = [p[0] for p in parts]
    assert texts[:2] == ["▾", "Member"] and texts[3:] == ["new", "1 of 2"]
    assert texts[2] == "App::Document"
    cut = laid_out(title, "▾", 38, len, len, gap=2, edge=1)
    assert cut[2][0].startswith("…") and cut[2][0].endswith("ment")
    assert cut[-1][1] + cut[-1][2] <= 38
    assert parts[-1][1] + parts[-1][2] <= 44 and parts[2][3] and not parts[0][3]
    narrow = laid_out(title, "▾", 10, len, len)
    assert [p[0] for p in narrow] == ["▾", "Member", "new", "1 of 2"]


def test_the_path_takes_the_longest_titles_that_fit():
    path = Path("A" * 80)
    tried = []

    def fits(line, _rest):
        tried.append(max(len(c.text) for c in line))
        return len(tried) == 2

    line, _ = path.fitted(fits)
    assert len(tried) == 2 and tried[1] < tried[0] and len(line[0].text) == tried[1]
    line, _ = path.fitted(lambda *_: False)
    assert len(line[0].text) <= LONGEST[-1]  # none fits: the shortest
    assert LONGEST == tuple(sorted(LONGEST, reverse=True))


def test_a_click_is_an_act_unless_it_led_to_another():
    a = Attention()
    a.pressed("code")
    assert a.clicked() == "code" and a.clicked() == ""
    a.pressed("code")
    a.act("lenses")  # the click opened it
    assert a.clicked() == "" and a.focus == "lenses"


def desk() -> Desk:
    d = Desk()
    for id, area in (("explorer", "left"), ("chat", "right")):
        d.register(id, id.title(), area=area)
    return d


def led_to(d: Desk, op: dict) -> list[Event]:
    was = shown(d)
    d.apply(op)
    return events(op, was, shown(d))


def test_an_op_tells_what_opened_closed_moved_and_by_whom():
    d = desk()
    assert led_to(d, {"op": "hide", "surface": "chat"}) == [Event(W.CLOSED, "chat", W.HAND)]
    assert led_to(d, {"op": "hide", "surface": "chat"}) == []
    assert led_to(d, {"op": "show", "surface": "chat"}) == [Event(W.OPENED, "chat", W.HAND)]
    d.apply({"op": "standard"})
    assert Event(W.MOVED, "chat", W.AGENT) in led_to(
        d, {"op": "float", "surface": "chat", "by": "agent"}
    )
    sized = led_to(d, {"op": "size", "surface": "chat", "w": 0.3, "h": 0.3})
    assert sized == [Event(W.RESIZED, "chat", W.HAND)]
    assert led_to(d, {"op": "shrink", "surface": "chat"})[0] == Event(W.CLOSED, "chat", W.HAND)
    assert led_to(d, {"op": "scheme", "value": "light"}) == []
    d.apply({"op": "hide", "surface": "explorer"})
    back = led_to(d, {"op": "standard"})
    assert all(e.by == W.RULE for e in back)  # it named none of them


def test_the_wheel_and_a_drag_become_ops():
    d, t = desk(), Turning()
    assert [t.steps(x) for x in (60, 60, -30, -90, 250)] == [0, 1, 0, -1, 2]
    d.apply(d.wheel(1, 0.5, 0.5))
    assert d.view["zoom"] > 1
    d.apply({"op": "view"})
    d.apply(d.wheel_pans(0, 120))
    assert d.view["y"] < 0 and d.view["x"] == 0
    d.apply({"op": "view"})
    d.apply(d.wheel_pans(0, 120, sideways=True))
    assert d.view["x"] < 0 and d.view["y"] == 0
    d.apply({"op": "view"})
    d.apply({"op": "float", "surface": "chat"})
    assert d.let_go_at("chat", -5, 7) == {"op": "move", "surface": "chat", "x": 0.0, "y": 0.95}
    d.apply({"op": "zoom", "value": 0.5})
    assert d.let_go_at("chat", -5, 7)["x"] == -3.0
