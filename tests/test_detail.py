"""How much detail nodes show for the room they have."""

from graphkit_core.perspective import Detail, detail_lines, rolled_out


def test_few_nodes_with_room_roll_out_and_stay_until_crowded():
    d = Detail()
    assert rolled_out(d, 8, 2.0, now=False)
    assert not rolled_out(d, 8, 1.1, now=False)  # not enough room to roll out
    assert rolled_out(d, 8, 1.1, now=True)  # but enough to stay rolled out
    assert not rolled_out(d, 8, 0.7, now=True)
    assert not rolled_out(d, 40, 3.0, now=False)  # too many nodes: names only
    assert not rolled_out(d, 0, 3.0, now=False)


def test_detail_lines():
    lines = detail_lines({"file": "a.cpp", "line": 3, "doc": "x" * 80, "more": 1}, 3)
    assert lines[:2] == ("file: a.cpp", "line: 3")
    assert len(lines) == 3 and lines[2].endswith("…") and len(lines[2]) < 50
