from graphkit_core.presence import (
    BUTTON,
    HIDDEN,
    KEYBOARD,
    NEAR,
    PRESENTED,
    RESTING,
    TALK,
    TYPES,
    Presence,
    is_near,
)


def resting() -> Presence:
    p = Presence(TALK)
    assert p.state == HIDDEN and p.look(True, (), 0) == HIDDEN
    p.show(True)
    p.look(False, (), 0)
    assert p.state == RESTING
    return p


def test_it_opens_when_the_pointer_comes_close_and_rests_a_while_after_it_left():
    p = resting()
    assert p.look(True, (), 10) == NEAR
    assert p.look(False, (), 11) == NEAR
    assert p.look(False, (), 12.4) == NEAR
    assert p.look(True, (), 12.4) == NEAR  # back again: it starts anew
    assert p.look(False, (), 13) == NEAR
    assert p.look(False, (), 14.5) == RESTING


def test_a_held_button_or_the_keyboard_keeps_it_open():
    p = resting()
    p.look(True, (), 0)
    assert p.look(False, (BUTTON,), 100) == NEAR
    assert p.look(False, (KEYBOARD,), 200) == NEAR
    p.look(False, (), 201)
    assert p.look(False, (), 203) == RESTING
    assert p.look(False, (BUTTON,), 204) == RESTING  # a press elsewhere opens nothing


def test_presented_stays_until_the_guide_moves_on():
    p = resting()
    assert p.present(True, 0) == PRESENTED
    assert p.look(False, (), 100) == PRESENTED
    assert p.present(False, 100) == NEAR
    assert p.look(False, (), 101.6) == RESTING


def test_a_pin_keeps_it_and_escape_sends_it_away_until_the_pointer_left():
    p = resting()
    p.pin(True, 0)
    assert p.look(False, (), 100) == NEAR
    p.pin(False, 100)
    assert p.look(False, (), 102) == RESTING
    assert p.key() == NEAR and p.look(False, (KEYBOARD,), 200) == NEAR
    p.look(True, (), 201)
    assert p.rest() == RESTING and p.look(True, (), 202) == RESTING
    p.look(False, (), 203)
    assert p.look(True, (), 204) == NEAR


def test_the_types_say_how_the_others_would_behave():
    assert set(TYPES) == {"tool", "workspace", "reference", "signal"}
    work = Presence(TYPES["workspace"])
    work.show(True)
    assert work.look(True, (), 0) == RESTING  # never opened by a mouse that passes
    work.key()
    assert work.look(False, (), 1000) == NEAR


def test_near():
    assert is_near((100, 100, 50, 20), (60, 110)) and not is_near((100, 100, 50, 20), (59, 110))
    assert is_near((100, 100, 50, 20), (120, 105)) and not is_near((100, 100, 50, 20), (65, 65))
