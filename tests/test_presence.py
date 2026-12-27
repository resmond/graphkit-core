from graphkit_core.mwidget.kinds import described, traits
from graphkit_core.presence import (
    BUTTON,
    HIDDEN,
    KEYBOARD,
    MENU,
    NEAR,
    PRESENTED,
    RESTING,
    TYPES,
    Presence,
    is_near,
)

TALK = traits(described("talk card"))


def resting(traits=TYPES["tool"]) -> Presence:
    """A resting panel; by default a tool other than the talk panel (the pointer wakes it)."""
    p = Presence(traits)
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


# ---- the talk panel: opened when asked, never by a pointer passing by (the owner, 2026-12-21)
def test_a_resting_talk_panel_stays_resting_with_the_pointer_near():
    p = resting(TALK)
    for t in range(20):
        assert p.look(True, (), t * 0.08) == RESTING


def test_a_click_opens_it_and_the_pointer_on_it_keeps_it_open():
    p = resting(TALK)
    assert p.click() == NEAR
    for t in range(1, 50):
        assert p.look(True, (), t * 0.1) == NEAR  # well past recedes_after
    assert p.look(False, (), 5) == NEAR
    assert p.look(False, (), 6.4) == NEAR
    assert p.look(False, (), 6.5) == RESTING  # 1.5 s after the pointer left


def test_what_holds_it_still_holds_a_talk_panel_opened_by_a_click():
    for hold in (BUTTON, MENU, KEYBOARD):
        p = resting(TALK)
        p.click()
        assert p.look(False, (hold,), 100) == NEAR, hold
        p.look(False, (), 101)
        assert p.look(False, (), 102.5) == RESTING


def test_a_second_click_rests_it():
    p = resting(TALK)
    p.click()
    assert p.click() == RESTING
    assert p.look(True, (), 1) == RESTING  # the pointer still on it: it stays rested
    assert p.click() == NEAR
    p.present(True, 2)
    assert p.click() == RESTING  # presented: a click rests it too
    p.pin(True, 3)
    assert p.click() == NEAR  # its pin keeps it


def test_key_present_and_pin_open_a_talk_panel_as_before():
    p = resting(TALK)
    assert p.key() == NEAR and p.look(False, (KEYBOARD,), 1) == NEAR
    p.rest()
    assert p.present(True, 2) == PRESENTED and p.present(False, 3) == NEAR
    assert p.look(False, (), 4.5) == RESTING
    assert p.pin(True, 5) == NEAR and p.look(False, (), 100) == NEAR


def test_only_the_talk_panel_takes_clicks_and_other_tools_still_wake_by_pointer():
    tool = resting()
    assert tool.click() == RESTING  # no CLICK in the tool type's wakes_by
    assert tool.look(True, (), 1) == NEAR
