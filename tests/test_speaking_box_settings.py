"""The spreads of the speaking box: what each begins with, and what a round offers."""

from graphkit_core.options import Choices
from graphkit_core.speaking_box.settings import ACROSS, DOWN, PACE, SIZE
from graphkit_core.speaking_box.stand import OFF
from graphkit_core.speaking_box.travel import PACES


def test_the_pace_begins_where_the_person_left_it():
    offered = [k for k, _ in Choices((PACE,)).offered("pace")]
    assert offered == ["0.3", "0.45", "0.75"]
    assert PACES["0.3"].fastest > PACES["0.45"].fastest > PACES["0.75"].fastest
    assert OFF == (1.5, 0.75)


def test_the_small_form_begins_as_it_was_with_one_to_each_side():
    assert [k for k, _ in Choices((SIZE,)).offered(SIZE.name)] == ["0.8", "1", "1.3"]
    assert [k for k, _ in Choices((ACROSS,)).offered("across")] == ["1", "1.5", "2"]
    assert [k for k, _ in Choices((DOWN,)).offered("down")] == ["0.25", "0.75", "1.25"]
