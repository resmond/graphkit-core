"""The two forms of the speaking box, and the bars that follow the voice (D103)."""

import pytest

from graphkit_core.speaking_box import forms
from graphkit_core.speaking_box.forms import Bars, may_shrink


def test_when_the_box_may_be_shrunk():
    assert may_shrink(True, (), False) and may_shrink(True, ("Next",), False)
    assert not may_shrink(False, (), False)  # nobody reads: its words are all there is
    assert not may_shrink(True, ("Carry on", "Stop"), False)
    assert not may_shrink(True, (), True)


def test_the_bars_are_the_last_moments_and_come_to_rest():
    bars = Bars()
    assert not bars.follow(None, 5.0)
    for i in range(1, 5):
        assert bars.follow(0.2 * i, 5.0 + forms.BAR_STEP * i + 0.001)
    assert list(bars.levels)[-4:] == pytest.approx([0.2, 0.4, 0.6, 0.8])
    now = 5.0 + forms.BAR_STEP * 5
    while bars.follow(None, now):
        now += 0.04
        assert now < 8
    assert not any(bars.levels)
