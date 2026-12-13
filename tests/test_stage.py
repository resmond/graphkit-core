import pytest

from graphkit_core.stage import CODE, REVIEW, Path, Stage, on_stage, shorten, start_title


def review(key: str = "", title: str = "") -> Stage:
    return Stage(REVIEW, key, title or key)


def says(path: Path) -> list[str]:
    return [c.full for c in path.crumbs()[0]]


def test_a_review_takes_the_stage_from_the_code_and_both_from_the_graph():
    one, code = review("a"), Stage(CODE, "u")
    assert on_stage() is None
    assert on_stage(one, code) is one
    assert on_stage(None, code) is code


def test_an_earlier_stage_keeps_the_later_ones_until_something_new_is_opened():
    path = Path("Thing")
    path.open(review())
    path.open(review("a"))  # the change is picked now: the same stage
    assert says(path) == ["Start: Thing", "Review: a"]
    path.open(review("b"))
    path.go(0)
    assert [c.where for c in path.crumbs()[0]] == ["here", "later", "later"]
    path.open(review("b"))  # it is on the path: gone to
    assert (path.at, len(path.stages)) == (2, 3)
    path.go(0)
    path.open(Stage(CODE, "u", "f()"))
    assert says(path) == ["Start: Thing", "Code: f()"]


def test_the_first_is_always_the_start():
    path = Path()
    path.open(Stage("graph"))
    assert (path.at, says(path)) == (0, ["Start"])
    path.open(review("a"))
    path.call_start("12 nodes")
    assert says(path) == ["Start: 12 nodes", "Review: a"]
    assert path.describe()[1] == {"target": "path.1", "stage": "Review: a", "here": True}
    path.restart("other")
    assert says(path) == ["Start: other"]
    with pytest.raises(ValueError):
        path.go(1)


def test_a_long_path_keeps_its_ends_in_the_line_and_the_rest_in_a_menu():
    path = Path("s")
    for n in range(12):
        path.open(review(f"r{n}"))
    line, rest = path.crumbs(8)
    assert [c.number for c in line] == [0, 6, 7, 8, 9, 10, 11, 12]
    assert [c.number for c in rest] == [1, 2, 3, 4, 5]
    path.go(5)
    line, _ = path.crumbs(8)
    assert len(line) == 8 and line[0].number == 0 and 5 in [c.number for c in line]


def test_titles():
    assert shorten("abc", 5) == "abc"
    assert shorten("abcdefghij", 7) == "abc…hij"
    assert start_title(["A"]) == "A"
    assert start_title(["A", "B"]) == "2 nodes"
    assert start_title([]) == ""
