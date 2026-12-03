"""Layered layout: properties, not exact coordinates."""

import time

from graphkit_core.model import layered_layout

W, H = 160.0, 60.0


def size(_):
    return W, H


def overlaps(pos):
    boxes = sorted(pos.values())
    for i, (x1, y1) in enumerate(boxes):
        for x2, y2 in boxes[i + 1 :]:
            if x2 >= x1 + W:
                break
            if abs(y1 - y2) < H:
                return True
    return False


def crossings(pos, edges):
    """Edge crossings between consecutive layers (straight segments)."""
    segs = [(pos[a], pos[b]) for a, b in edges]
    n = 0
    for i, ((ax, ay), (bx, by)) in enumerate(segs):
        for (cx, cy), (dx, dy) in segs[i + 1 :]:
            if ax == cx and bx == dx and (ay - cy) * (by - dy) < 0:
                n += 1
    return n


def tree(n):
    """3-ary tree, edges child -> parent (like INHERITS)."""
    return [f"n{i}" for i in range(n)], [(f"n{i}", f"n{(i - 1) // 3}") for i in range(1, n)]


def test_every_node_placed_without_overlap_and_edges_flow_left_to_right():
    nodes, edges = tree(40)
    pos = layered_layout(nodes, edges, size)
    assert set(pos) == set(nodes)
    assert not overlaps(pos)
    assert all(pos[a][0] < pos[b][0] for a, b in edges)


def test_cycles_terminate_and_still_place_everything():
    nodes = ["a", "b", "c", "d"]
    edges = [("a", "b"), ("b", "c"), ("c", "a"), ("c", "d")]  # a -> b -> c -> a, plus c -> d
    pos = layered_layout(nodes, edges, size)
    assert set(pos) == set(nodes) and not overlaps(pos)
    assert pos["c"][0] < pos["d"][0]


def test_ignores_self_loops_missing_ends_and_duplicate_edges():
    pos = layered_layout(["a", "b"], [("a", "a"), ("a", "zz"), ("a", "b"), ("a", "b")], size)
    assert set(pos) == {"a", "b"} and pos["a"][0] < pos["b"][0]


def test_components_are_stacked_without_overlap():
    nodes = ["a", "b", "c", "x", "y", "lonely"]
    pos = layered_layout(nodes, [("a", "b"), ("b", "c"), ("x", "y")], size)
    assert not overlaps(pos)
    assert pos["a"][1] < pos["x"][1] < pos["lonely"][1]  # largest component first


def test_sweeps_remove_an_avoidable_crossing():
    # One component (a1 -> b1 joins it). In input order a1 -> b2 crosses a2 -> b1;
    # a barycentre sweep puts b2 above b1 and the crossing goes.
    nodes = ["a1", "a2", "b1", "b2"]
    edges = [("a1", "b2"), ("a2", "b1"), ("a1", "b1")]
    assert crossings(layered_layout(nodes, edges, size, sweeps=0), edges) == 1
    assert crossings(layered_layout(nodes, edges, size), edges) == 0


def test_uses_each_nodes_own_size():
    sizes = {"wide": (400.0, 60.0), "next": (100.0, 60.0)}
    pos = layered_layout(["wide", "next"], [("wide", "next")], sizes.__getitem__, layer_gap=50)
    assert pos["next"][0] == 400.0 + 50


def test_five_thousand_nodes_quickly():
    nodes, edges = tree(5000)
    t = time.perf_counter()
    pos = layered_layout(nodes, edges, size)
    assert len(pos) == 5000
    assert time.perf_counter() - t < 2.0  # NodeGraphQt's auto-layout: 75 s for 2,000
