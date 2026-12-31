"""The lengths of what moves, as named entries of the design table."""

from graphkit_core.mwidget import design as D


def test_what_else_moves_has_its_length_by_name():
    """No widget keeps a length of its own (D89, pattern 6): the lengths that grew with the live
    reviews are entries here, beside the desk's one glide, which they do not join yet."""
    assert D.MOTION_MS == {"on": 220, "reduced": 0}
    assert D.LENGTHS_MS == {
        "box travels": 450,
        "options unfold": 260,
        "scriptpath unfolds": 200,
        "scriptpath fades": 180,
        "veil fades": 260,
        "tick is seen": 300,
        "light flashes": 350,
    }
    assert D.LOOKS_MS == {"target": 100, "scriptpath": 60, "scriptpath covers": 400, "zones": 1000}
