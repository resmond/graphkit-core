"""Space: bids up, one choice, grants down (D43). The panels are those of qt-graphkit's
``docs/space.md``, at its three window sizes."""

import itertools
import time

import pytest

from graphkit_core.space import (
    COLUMN,
    GAP,
    HIDDEN,
    ROW,
    Attention,
    Form,
    Pin,
    Plan,
    Rect,
    Split,
    clear_place,
    decide,
    interest,
    largest_beside,
    may_move,
    review_plan,
)

CODE = (900, 600)  # about 100 characters by 25 lines, with what is around them


def strip(worth):
    return Form("strip", (44, 160), (44, 160), worth, shelf=True)


PLAN = Plan(
    {
        "lenses": (
            Form("full", (520, 560), (760, 1000), 1),
            Form("list", (320, 260), (420, 600), 0.6),
            strip(0.15),
        ),
        "code": (
            Form("full", CODE, (1500, 1300), 1),
            Form("part", (620, 300), (900, 500), 0.6),
            strip(0.15),
            HIDDEN,
        ),
        "graph": (
            Form("full", (900, 600), (9999, 9999), 1),
            Form("map", (340, 240), (600, 420), 0.5),
            strip(0.1),
        ),
        "properties": (
            Form("full", (380, 420), (460, 900), 1),
            Form("short", (280, 170), (360, 240), 0.5),
            strip(0.1),
            HIDDEN,
        ),
        "talk": (Form("full", (460, 130), (480, 130), 1), Form("small", (200, 36), (200, 36), 0.6)),
    },
    Split(ROW, (Split(COLUMN, ("lenses", "talk")), "code", Split(COLUMN, ("graph", "properties")))),
    {"graph": ("properties",), "lenses": ("graph",), "code": ("lenses",)},
)
SIZES = [(3440, 1380), (1920, 1000), (1280, 700)]


def inside_and_apart(got, size):
    for r in got.places.values():
        assert r.x >= 0 and r.y >= 0 and r.x + r.width <= size[0] and r.y + r.height <= size[1]
    for a, b in itertools.combinations(got.places.values(), 2):
        assert (
            a.x + a.width <= b.x
            or b.x + b.width <= a.x
            or a.y + a.height <= b.y
            or b.y + b.height <= a.y
        ), (a, b)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("focus", ["graph", "code", "lenses"])
def test_the_focus_gets_its_full_form_at_every_size_it_fits(size, focus):
    got = decide(PLAN, size, focus)
    least = PLAN.panels[focus][0].least
    assert got.forms[focus] == "full"
    assert got.places[focus].width >= least[0] and got.places[focus].height >= least[1]
    inside_and_apart(got, size)


def test_bystanders_never_outvote_the_focus():
    """The first lesson: on the small window three full side panels are worth more together."""
    got = decide(PLAN, (1280, 700), "graph")
    assert got.forms["graph"] == "full" and got.forms["code"] in ("strip", "hidden")


def test_small_forms_stand_on_the_shelf_not_in_a_column_of_their_own():
    """The second lesson: two strips take one strip's width together."""
    got = decide(PLAN, (1280, 700), "code", pins={"graph": Pin("strip"), "lenses": Pin("strip")})
    a, b = got.places["lenses"], got.places["graph"]
    assert a.x == b.x == 0 and a.width == b.width == 44 and b.y == a.height + GAP
    assert got.places["code"].width > 1280 - 44 - 480  # at most the talk panel beside it


def test_the_wide_window_keeps_everything_full():
    for focus in ("graph", "code", "lenses"):
        assert set(decide(PLAN, SIZES[0], focus).forms.values()) == {"full"}


def test_what_is_left_over_goes_to_the_focus_first():
    by_code = decide(PLAN, SIZES[0], "code").places
    by_graph = decide(PLAN, SIZES[0], "graph").places
    assert by_code["code"].width == 1500 and by_graph["code"].width < 1500
    assert by_graph["graph"].width > by_code["graph"].width


def test_a_focus_that_cannot_have_its_best_form_comes_as_near_to_it_as_it_can():
    size = (900, 560)  # too low for the full form
    got = decide(PLAN, size, "code")
    assert got.forms["code"] == "part" and got.places["code"].width >= 600
    assert got.forms["graph"] == "strip"  # a map beside it would take what the code needs
    inside_and_apart(got, size)


def test_of_two_nearly_equal_answers_the_one_nearer_to_now_wins():
    twins = Plan(
        {
            "a": (Form("one", (100, 100), (100, 100), 0.50), Form("two", (90, 90), (90, 90), 0.49)),
            "b": (Form("only", (100, 100), (100, 100), 1),),
        },
        Split(ROW, ("a", "b")),
    )
    assert decide(twins, (400, 400), "b").forms["a"] == "one"
    assert decide(twins, (400, 400), "b", now={"a": "two"}).forms["a"] == "two"


def test_a_round_settles_at_once():
    """Deciding again from what was decided changes nothing: no circles."""
    for size, focus in itertools.product(SIZES, PLAN.names()):
        got = decide(PLAN, size, focus)
        assert decide(PLAN, size, focus, now=got.forms) == got


def test_a_pin_keeps_the_form_and_the_size():
    got = decide(PLAN, SIZES[1], "code", pins={"lenses": Pin("full", (600, 700))})
    assert got.forms["lenses"] == "full" and got.places["lenses"].width == 600
    assert got.forms["code"] == "full"


def test_when_nothing_fits_everything_stays():
    assert decide(PLAN, (100, 100), "code") is None
    assert decide(PLAN, (1280, 700), "no such panel") is None


@pytest.mark.parametrize("size", [(3360, 1250), (1840, 870), (1200, 570)])  # the graph's room
def test_the_plan_of_a_review_serves_code_and_graph(size):
    strips = {"lenses": (30, 120), "code": (30, 200)}
    code = {"part": (620, 330), "full": (960, 560), "wish": (1300, 1250)}
    plan = review_plan(strips, code, (480, 520))
    for focus in ("code", "graph", "lenses"):
        got = decide(plan, size, focus)
        assert got.forms[focus] == "full"
        inside_and_apart(got, size)
    assert "code" not in review_plan({"lenses": (30, 120)}, {}, (480, 520)).names()


def test_with_the_graph_off_stage_the_code_has_all_that_is_free():
    strips, size = {"lenses": (30, 120), "code": (30, 200)}, (2540, 1300)
    code = {"part": (620, 330), "full": (960, 560), "wish": (1300, 1250)}
    plan = review_plan(strips, code, (480, 520), graph=False)
    for focus in ("code", "graph", "lenses"):  # it stands still, whatever is clicked
        got = decide(plan, size, focus)
        assert got.places["lenses"].width == 760
        assert got.places["code"].width > 2540 - 760 - 40
        assert got.places["code"].height == 1300
    alone = decide(review_plan({"lenses": (30, 120)}, {}, (480, 520), False), size, "lenses")
    assert alone.places["lenses"].width == 760  # a line of text is no longer for that


def test_interest_follows_the_focus_and_its_ties():
    care = interest(PLAN, "code")
    assert care["code"] > care["lenses"] > care["graph"] == care["talk"]


def test_a_decision_is_quick():
    began = time.perf_counter()
    for size, focus in itertools.product(SIZES, PLAN.names()):
        decide(PLAN, size, focus)
    assert time.perf_counter() - began < 2  # for fifteen; a few hundredths of a second each


def test_the_room_beside_a_panel_placed_by_hand():
    room = Rect(0, 0, 1000, 600)
    assert largest_beside(room, Rect(0, 0, 300, 600)) == Rect(308, 0, 692, 600)
    assert largest_beside(room, Rect(700, 100, 300, 200)) == Rect(0, 0, 692, 600)
    assert largest_beside(room, Rect(100, 0, 900, 100)).y == 108


def test_the_focus_is_an_act_and_ends_when_its_panel_closes():
    a = Attention()
    assert a.act("lenses") and not a.act("lenses") and a.act("code")
    assert not a.closed("lenses") and a.focus == "code"
    assert a.closed("code") and a.focus == ""


def test_nothing_moves_under_a_pressed_mouse_or_while_typing():
    assert may_move(False, False, 0) and may_move(False, True, 5)
    assert not may_move(True, False, 9) and not may_move(False, True, 0.2)


def test_a_small_panel_goes_to_the_nearest_place_that_covers_nothing():
    room, home = Rect(0, 0, 1000, 800), Rect(700, 700, 300, 100)
    code, button = Rect(500, 0, 500, 790), Rect(800, 750, 100, 30)
    assert clear_place(room, home, [], []) == home
    assert clear_place(room, home, [], [Rect(0, 0, 400, 400)]) == home
    assert clear_place(room, home, [button], [code]) == Rect(500 - GAP - 300, 700, 300, 100)
    other = Rect(200, 700, 50, 50)  # rather not on this one either
    at = clear_place(room, home, [button], [code], [other])
    assert at == Rect(500 - GAP - 300, 700 - GAP - 100, 300, 100)


def test_a_small_panel_without_free_room_covers_no_button_or_stays():
    room, home = Rect(0, 0, 1000, 800), Rect(700, 700, 300, 100)
    button = Rect(800, 750, 100, 30)
    at = clear_place(room, home, [button], [room])  # all of it is taken: off the button at least
    assert at == Rect(700, 750 - GAP - 100, 300, 100)
    assert clear_place(room, home, [room], []) == home
