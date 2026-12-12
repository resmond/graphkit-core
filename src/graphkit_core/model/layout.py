"""Layered graph layout (Sugiyama-style), pure Python and linear-ish in nodes + edges.

NodeGraphQt's own ``auto_layout_nodes`` grows roughly quadratically (16.6 s for 1,000 nodes,
75 s for 2,000; Phase 1b timing), so the view uses this instead and sets positions directly.

Steps, each about O(V + E):
  1. connected components (laid out separately, then stacked top to bottom, largest first)
  2. cycle breaking: edges that close a cycle in a depth-first walk are treated as reversed
  3. ranks by longest path from the sources, so every edge points to a later rank
  4. order within each rank by barycentre sweeps (down, then up), to cut crossings
  5. coordinates: ranks left to right (edges flow from output ports on the right to input
     ports on the left), nodes top to bottom, each rank centred on its component
  6. with an ``aspect`` (the width over the height of the room it will be shown in), a long
     rank wraps into columns side by side, as many rows to a column as brings the whole
     layout's shape closest to the room's, so it fills a wide screen rather than a tall strip;
     nodes without edges are placed together, wrapped the same way, below the rest

Positions are the top-left corner of each node, in scene units.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Callable, Iterable

Size = Callable[[str], tuple[float, float]]


def _default_size(_: str) -> tuple[float, float]:
    return 160.0, 60.0


def layered_layout(
    nodes: Iterable[str],
    edges: Iterable[tuple[str, str]],
    size: Size | None = None,
    rank_gap: float = 80.0,
    node_gap: float = 30.0,
    component_gap: float = 80.0,
    sweeps: int = 4,
    aspect: float | None = None,
) -> dict[str, tuple[float, float]]:
    """Positions for ``nodes``; ``edges`` are (source, target) pairs, others are ignored.
    ``aspect``: the room's width over its height; long ranks wrap to match it."""
    size = size or _default_size
    if aspect:  # sizes are read once per wrap tried: keep them
        known: dict[str, tuple[float, float]] = {}
        measure = size

        def size(v: str) -> tuple[float, float]:
            if v not in known:
                known[v] = measure(v)
            return known[v]

    order = list(dict.fromkeys(nodes))
    present = set(order)
    succ: dict[str, list[str]] = defaultdict(list)
    und: dict[str, set[str]] = defaultdict(set)
    for a, b in edges:
        if a in present and b in present and a != b and b not in succ[a]:
            succ[a].append(b)
            und[a].add(b)
            und[b].add(a)

    positions: dict[str, tuple[float, float]] = {}
    y_offset = 0.0
    comps = sorted(_components(order, und), key=len, reverse=True)
    if aspect:  # nodes without edges: one block that wraps, not one tall column
        alone = [c[0] for c in comps if len(c) == 1]
        comps = [c for c in comps if len(c) > 1] + ([alone] if alone else [])
    for comp in comps:
        by_rank = _ranks(comp, succ)
        _order_ranks(by_rank, succ, sweeps)
        rows = _rows_for(by_rank, size, rank_gap, node_gap, aspect) if aspect else None
        height = _place(by_rank, size, rank_gap, node_gap, y_offset, positions, rows)
        y_offset += height + component_gap
    return positions


def ranks(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Each node's rank in the layered layout: the longest path to it from a source, along
    ``edges`` (cycles broken as the layout breaks them). A node without edges has rank 0."""
    order = list(dict.fromkeys(nodes))
    present = set(order)
    succ: dict[str, list[str]] = defaultdict(list)
    und: dict[str, set[str]] = defaultdict(set)
    for a, b in edges:
        if a in present and b in present and a != b and b not in succ[a]:
            succ[a].append(b)
            und[a].add(b)
            und[b].add(a)
    out: dict[str, int] = {}
    for comp in _components(order, und):
        for i, rank in enumerate(_ranks(comp, succ)):
            out.update(dict.fromkeys(rank, i))
    return out


def _components(order: list[str], und: dict[str, set[str]]) -> list[list[str]]:
    seen: set[str] = set()
    comps = []
    for start in order:
        if start in seen:
            continue
        comp, queue = [], deque([start])
        seen.add(start)
        while queue:
            v = queue.popleft()
            comp.append(v)
            for w in sorted(und[v]):
                if w not in seen:
                    seen.add(w)
                    queue.append(w)
        comps.append(comp)
    return comps


def _acyclic_edges(comp: list[str], succ: dict[str, list[str]]) -> dict[str, list[str]]:
    """Successor lists with cycle-closing (back) edges reversed, via iterative DFS."""
    members = set(comp)
    state: dict[str, int] = {}  # 1 = on the stack, 2 = done
    dag: dict[str, list[str]] = defaultdict(list)
    for root in comp:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(succ.get(root, ())))]
        while stack:
            v, it = stack[-1]
            w = next(it, None)
            if w is None:
                state[v] = 2
                stack.pop()
                continue
            if w not in members:
                continue
            if state.get(w) == 1:  # back edge: closes a cycle, keep it reversed
                dag[w].append(v)
            else:
                dag[v].append(w)
                if w not in state:
                    state[w] = 1
                    stack.append((w, iter(succ.get(w, ()))))
    return dag


def _ranks(comp: list[str], succ: dict[str, list[str]]) -> list[list[str]]:
    dag = _acyclic_edges(comp, succ)
    indeg = {v: 0 for v in comp}
    for v in comp:
        for w in dag[v]:
            indeg[w] += 1
    rank = {v: 0 for v in comp}
    queue = deque(v for v in comp if indeg[v] == 0)
    while queue:  # Kahn's order; longest path from the sources
        v = queue.popleft()
        for w in dag[v]:
            rank[w] = max(rank[w], rank[v] + 1)
            indeg[w] -= 1
            if indeg[w] == 0:
                queue.append(w)
    out: list[list[str]] = [[] for _ in range(max(rank.values(), default=0) + 1)]
    for v in comp:
        out[rank[v]].append(v)
    return out


def _order_ranks(ranks: list[list[str]], succ: dict[str, list[str]], sweeps: int) -> None:
    """Barycentre sweeps: sort each rank by the mean position of its neighbours in the
    previous (down sweep) or next (up sweep) rank. Ties keep the current order."""
    pred: dict[str, list[str]] = defaultdict(list)
    for v, ws in succ.items():
        for w in ws:
            pred[w].append(v)
    neighbours = {v: pred[v] + succ.get(v, []) for rank in ranks for v in rank}

    def sweep(seq: Iterable[int], ref_step: int) -> None:
        for i in seq:
            ref = {v: k for k, v in enumerate(ranks[i + ref_step])}
            keys: dict[str, tuple[float, int]] = {}
            for k, v in enumerate(ranks[i]):
                ks = [ref[w] for w in neighbours[v] if w in ref]
                keys[v] = (sum(ks) / len(ks) if ks else k, k)  # ties keep the current order
            ranks[i].sort(key=keys.__getitem__)

    n = len(ranks)
    for _ in range(sweeps):
        sweep(range(1, n), -1)
        sweep(range(n - 2, -1, -1), +1)


def _columns(
    ranks: list[list[str]], size: Size, node_gap: float, rows: int | None
) -> list[list[tuple[list[str], list[tuple[float, float]], float, float]]]:
    """Each rank as its columns (a rank wraps after ``rows`` nodes): (nodes, sizes, width,
    height) each."""
    out = []
    for rank in ranks:
        n = rows or max(len(rank), 1)
        cols = []
        for k in range(0, max(len(rank), 1), n):
            part = rank[k : k + n]
            sizes = [size(v) for v in part]
            width = max((w for w, _ in sizes), default=0.0)
            height = sum(h for _, h in sizes) + node_gap * max(len(part) - 1, 0)
            cols.append((part, sizes, width, height))
        out.append(cols)
    return out


def _extent(cols, rank_gap: float, node_gap: float) -> tuple[float, float]:
    wrap_gap = 2 * node_gap  # between a rank's own columns: less than between ranks
    width = sum(sum(c[2] for c in rank) + wrap_gap * (len(rank) - 1) for rank in cols)
    width += rank_gap * max(len(cols) - 1, 0)
    height = max((c[3] for rank in cols for c in rank), default=0.0)
    return width, height


def _rows_for(
    ranks: list[list[str]], size: Size, rank_gap: float, node_gap: float, aspect: float
) -> int | None:
    """Nodes per column that bring the layout's width over height closest to ``aspect``."""
    longest = max((len(rank) for rank in ranks), default=0)
    if longest < 2:
        return None
    best, best_rows = None, None
    # nodes per column for 1 to 60 columns in the longest rank (each tried costs O(V))
    for rows in sorted({math.ceil(longest / c) for c in range(1, min(longest, 60) + 1)}):
        w, h = _extent(_columns(ranks, size, node_gap, rows), rank_gap, node_gap)
        if w <= 0 or h <= 0:
            continue
        # how far the shape is from the room's, on a log scale (twice as wide = half as tall)
        miss = abs(math.log((w / h) / aspect))
        if best is None or miss < best - 1e-9:
            best, best_rows = miss, rows
    return None if best_rows == longest else best_rows


def _place(
    ranks: list[list[str]],
    size: Size,
    rank_gap: float,
    node_gap: float,
    y_offset: float,
    positions: dict[str, tuple[float, float]],
    rows: int | None = None,
) -> float:
    cols = _columns(ranks, size, node_gap, rows)
    _, total = _extent(cols, rank_gap, node_gap)
    x = 0.0
    for rank in cols:
        for k, (part, sizes, width, height) in enumerate(rank):
            if k:
                x += 2 * node_gap
            y = y_offset + (total - height) / 2
            for v, (_, h) in zip(part, sizes, strict=True):
                positions[v] = (x, y)
                y += h + node_gap
            x += width
        x += rank_gap
    return total
