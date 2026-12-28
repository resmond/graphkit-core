"""Layout segments: properties of the shapes, not exact coordinates."""

import math
import random
import time
from itertools import combinations, pairwise

import pytest

from graphkit_core.model import layered_layout
from graphkit_core.model.framing import Rect
from graphkit_core.segments import Join, Shape, flow

SLACK = 1e-6
MIDDLE = {"left": (0, 0.5), "right": (1, 0.5)}


def size(name):
    return (len(name) * 8.0 + 18, 33.0)


def course_points(shape, c):
    a, b = shape.items[c.source], shape.items[c.target]
    (ox, oy), (ix, iy) = MIDDLE[c.leaves], MIDDLE[c.enters]
    start = (a.x + ox * a.width, a.y + oy * a.height)
    return [start, *c.via, (b.x + ix * b.width, b.y + iy * b.height)]


def cuts(a, b, r):
    """Does the straight piece from a to b run through the inside of r?"""
    lo, hi = 0.0, 1.0
    for start, to, low, high in (
        (a[0], b[0], r.x + SLACK, r.x + r.width - SLACK),
        (a[1], b[1], r.y + SLACK, r.y + r.height - SLACK),
    ):
        if abs(to - start) < 1e-12:
            if not low < start < high:
                return False
            continue
        t, u = sorted(((low - start) / (to - start), (high - start) / (to - start)))
        lo, hi = max(lo, t), min(hi, u)
    return lo < hi


def hidden(shape, own=False):
    """(source, target, item) for each link that behind an item; ``own``: its two ends count."""
    return [
        (c.source, c.target, n)
        for c in shape.courses
        for n, r in shape.items.items()
        if (own or n not in (c.source, c.target))
        and any(cuts(a, b, r) for a, b in pairwise(course_points(shape, c)))
    ]


def faults(shape):
    w, h = shape.size
    out = [
        n
        for n, r in shape.items.items()
        if min(r.x, r.y) < -SLACK or r.x + r.width > w + SLACK or r.y + r.height > h + SLACK
    ]
    out += [
        c
        for c in shape.courses
        for x, y in c.via
        if not (-SLACK <= x <= w + SLACK and -SLACK <= y <= h + SLACK)
    ]
    out += [
        (a, b)
        for (a, r), (b, s) in combinations(shape.items.items(), 2)
        if r.x < s.x + s.width - SLACK
        and s.x < r.x + r.width - SLACK
        and r.y < s.y + s.height - SLACK
        and s.y < r.y + r.height - SLACK
    ]
    names = {"", *shape.items}
    return (
        out
        + [j for j in shape.joins if j.at not in names]
        + [shape.head] * (shape.head not in names)
    )


# which module of a small program uses which: links that skip layers, and none that goes back
MODULES = ["app", "views", "tools", "session", "store", "model", "labels", "text"]
USES = [
    ("app", "views"),
    ("app", "tools"),
    ("app", "model"),
    ("views", "session"),
    ("views", "text"),
    ("tools", "session"),
    ("tools", "labels"),
    ("session", "store"),
    ("store", "model"),
    ("store", "labels"),
    ("model", "text"),
    ("app", "text"),
]


def random_flow(rng, most=30):
    names = [f"n{i}" for i in range(rng.randint(2, most))]
    links = [(rng.choice(names), rng.choice(names)) for _ in range(rng.randint(1, 2 * most))]
    if rng.random() < 0.3:  # one that leads to all: a long layer, which wraps
        links += [("n0", n) for n in names[1:]]
    sizes = {n: (rng.uniform(20, 220), rng.uniform(16, 90)) for n in names}
    return names, links, sizes.__getitem__


def test_without_the_request_the_places_are_the_layered_layouts():
    rng = random.Random(3)
    for _ in range(60):
        names, links, sizes = random_flow(rng)
        aspect = rng.choice([None, 0.6, 1.6])
        shape = flow(names, links, sizes, aspect=aspect)
        there = layered_layout(names, links, sizes, aspect=aspect)
        assert {n: (r.x, r.y) for n, r in shape.items.items()} == there
        assert all((r.width, r.height) == sizes(n) for n, r in shape.items.items())
        assert not faults(shape) and not any(c.via for c in shape.courses)
        assert [(c.source, c.target) for c in shape.courses] == list(dict.fromkeys(links))


def test_a_clear_link_runs_behind_no_item():
    plain, clear = flow(MODULES, USES, size), flow(MODULES, USES, size, clear=True)
    assert hidden(plain)  # what the request is for
    assert not hidden(clear, own=True) and not faults(clear)


def test_clear_links_on_many_graphs():
    """Loops, links to oneself, several parts, wrapped layers and mixed sizes."""
    rng = random.Random(7)
    seen = {"back": 0, "wrapped": 0, "self": 0}
    for _ in range(300):
        names, links, sizes = random_flow(rng)
        aspect = rng.choice([None, 0.6, 1.6, 3.0])
        shape = flow(names, links, sizes, clear=True, aspect=aspect)
        assert not hidden(shape, own=True) and not faults(shape)
        assert all((c.leaves, c.enters) == ("right", "left") for c in shape.courses)
        plain = flow(names, links, sizes, aspect=aspect)
        dx = shape.items["n0"].x - plain.items["n0"].x
        dy = shape.items["n0"].y - plain.items["n0"].y
        for n, r in plain.items.items():  # nothing moves but the whole
            assert (shape.items[n].x, shape.items[n].y) == pytest.approx((r.x + dx, r.y + dy))
        seen["self"] += any(a == b for a, b in links)
        seen["back"] += any(shape.items[a].x > shape.items[b].x for a, b in links)
        seen["wrapped"] += aspect is not None and plain.size != flow(names, links, sizes).size
    assert min(seen.values()) > 20, seen


def test_clear_links_cost_at_most_a_gap_on_each_edge():
    rng = random.Random(11)
    for _ in range(60):
        names, links, sizes = random_flow(rng)
        plain, clear = flow(names, links, sizes), flow(names, links, sizes, clear=True)
        assert plain.size[1] <= clear.size[1] <= plain.size[1] + 2 * 30
        assert plain.size[0] <= clear.size[0] <= plain.size[0] + 2 * 15


def test_links_in_one_gap_do_not_lie_on_each_other():
    names = ["a", *(f"m{i}" for i in range(2)), "z", *(f"s{i}" for i in range(6))]
    links = [("a", "m0"), ("a", "m1"), ("m0", "z"), ("m1", "z")]
    links += [(f"s{i}", "m0") for i in range(6)]
    links += [(f"s{i}", "z") for i in range(6)]
    shape = flow(names, links, size, clear=True)
    level = [
        (p, q)
        for c in shape.courses
        for p, q in pairwise(c.via)
        if p[1] == q[1] and shape.items["m0"].x == p[0]
    ]
    assert len(level) == 6 and len(set(level)) == 6


def test_the_head_and_the_joins():
    shape = flow(["in", "work", "out"], [("in", "work"), ("work", "out")], size)
    assert shape.head == "in"
    assert shape.joins == (Join("in", "left", "fixed side"), Join("out", "right", "fixed side"))
    assert flow(["a", "b", "c"], [("a", "c"), ("b", "c")], size).head == ""


def test_the_same_input_gives_the_same_answer():
    assert flow(MODULES, USES, size, clear=True) == flow(MODULES, USES, size, clear=True)


def test_an_empty_flow_and_a_single_item():
    assert flow([], [], size) == Shape({}, (0.0, 0.0))
    assert flow(["a"], [], size, clear=True).items == {"a": Rect(0, 0, *size("a"))}


def test_bad_input_is_refused_by_name():
    with pytest.raises(ValueError, match="'b'"):
        flow(["a"], [("a", "b")], size)
    with pytest.raises(ValueError, match="'a'"):
        flow(["a", "a"], [], size)
    with pytest.raises(ValueError, match="gaps"):
        flow(["a"], [], size, clear=True, item_gap=0)


def test_a_large_graph_is_quick():
    nodes = [f"n{i}" for i in range(2000)]
    links = [(f"n{i}", f"n{(i - 1) // 3}") for i in range(1, 2000)]
    links += [(f"n{i}", f"n{i // 40}") for i in range(200, 2000, 3)]
    start = time.perf_counter()
    shape = flow(nodes, links, size, clear=True, aspect=16 / 9)
    assert time.perf_counter() - start < 3.0
    assert math.isfinite(shape.size[0]) and any(c.via for c in shape.courses)
