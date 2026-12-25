"""What the graph view shows, kept as a material (no Qt).

A query's answer is worth keeping with the work item it was asked for: the nodes and edges the
view shows, how they came to be shown (the trail's last steps: the query and its parameters),
the source, and the revision the graph was read at. ``view_material`` writes that as Markdown,
with an origin and anchors in the materials' format; ``keep_view_tool`` offers it to a model,
the user approving each one like ``add_material``.

Anchors are the selected nodes, or every shown node when none is selected, up to
``ANCHOR_LIMIT``: a long answer stays in the table, and the anchors stay a usable list.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.model import Node
from graphkit_core.node_text import commit_of
from graphkit_core.tools import ToolSpec, Words, detail, grouped, named
from graphkit_core.work_items.materials import LABEL_MAX, Materials
from graphkit_core.work_items.store import title_of

ANCHOR_LIMIT = 50
STEPS = 5  # trail steps that shape the graph, kept in the material
SHAPING = ("show", "query", "expand")  # trail operations that change which nodes are shown

Revision = Callable[[Node], "str | None"]  # the revision a node's graph was read at


@dataclass(frozen=True)
class ViewMaterial:
    title: str
    markdown: str
    origin: dict[str, str]
    anchors: list[dict[str, str]] = field(default_factory=list)
    nodes: int = 0
    edges: int = 0


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _call(op: str, args: dict[str, Any]) -> str:
    """A trail step as a call: ``query callers_of(name="fuse")``."""
    if op == "query":
        params = args.get("params") or {}
        inner = ", ".join(f"{k}={v!r}" for k, v in params.items())
        return f"query {args.get('name', '?')}({inner})"
    inner = ", ".join(f"{k}={v!r}" for k, v in args.items() if v not in (None, [], {}))
    return f"{op}({inner})"


def view_material(view: Any, revision: Revision = lambda node: None) -> ViewMaterial:
    """The view's graph as a material: Markdown, origin and anchors. ``view`` is a
    ``graph_tools.View``; ``revision`` gives the revision a node was read at (None: unknown)."""
    graph = view.graph
    nodes = sorted(graph.nodes.values(), key=lambda n: (n.type, n.label, n.id))
    if not nodes:
        raise ValueError("the view shows no nodes: nothing to keep")
    source = view.describe_source()
    name = source.name if source else "graph"
    steps = [s for s in view.trail.steps if s.op in SHAPING][-STEPS:]
    calls = [_call(s.op, dict(s.args)) for s in steps]
    revisions = sorted({r for r in (revision(n) for n in nodes) if r})
    selected = [i for i in view.selected if i in graph]
    lines = [f"# {name}: {len(nodes)} nodes, {len(graph.edges)} edges", ""]
    lines.append(f"- Source: {name}")
    if revisions:
        lines.append(f"- Read at: {', '.join(revisions)}")
    if calls:
        lines.append("- Shown by (last steps, oldest first):")
        lines += [f"  - `{c}`" for c in calls]
    if selected:
        lines.append(f"- Selected: {', '.join(f'`{i}`' for i in selected)}")
    lines += ["", "## Nodes", "", "| Type | Label | Id |", "|---|---|---|"]
    lines += [f"| {_cell(n.type)} | {_cell(n.label)} | `{_cell(n.id)}` |" for n in nodes]
    edges = sorted(graph.edges.values(), key=lambda e: (e.type, e.source, e.target))
    if edges:
        label = {n.id: n.label for n in nodes}
        lines += ["", "## Edges", "", "| From | Type | To |", "|---|---|---|"]
        lines += [
            f"| {_cell(label.get(e.source, e.source))} | {_cell(e.type)} "
            f"| {_cell(label.get(e.target, e.target))} |"
            for e in edges
        ]
    anchored = [graph.node(i) for i in selected] or nodes
    anchors = []
    for n in anchored[:ANCHOR_LIMIT]:
        a = {"node": n.id, "source": name}
        if rev := revision(n):
            a["revision"] = rev
        anchors.append(a)
    origin = {"note": f"graph view of {name}"}
    if calls:
        origin["command"] = calls[-1]
    if len(revisions) == 1:
        origin["commit"] = commit_of(revisions[0])
    title = f"{name}: {calls[-1]}" if calls else f"{name}: {len(nodes)} nodes"
    return ViewMaterial(title, "\n".join(lines) + "\n", origin, anchors, len(nodes), len(edges))


def keep_view_tool(
    make: Callable[[], ViewMaterial],
    materials: Callable[[], Materials],
    author: Callable[[], str] = lambda: "",
    made_with: Callable[[], str] = lambda: "",
) -> Sequence[ToolSpec]:
    """``keep_view``: what the view shows, as a private material of a work item (approval)."""

    def keep_view(
        id: str,  # noqa: A002
        summary: str,
        why: str = "",
        title: str = "",
        label: str = "",
    ) -> dict[str, Any]:
        vm = make()
        backend = made_with()
        m = materials().add(
            id,
            title or vm.title,
            vm.markdown,
            "md",
            "excerpt",
            vm.origin,
            why,
            summary,
            anchors=vm.anchors,
            author=author(),
            made_with={"backend": backend} if backend else None,
            label=label,
            tags=["graph-view"],
        )
        return {"material": m.id, "title": m.title, "nodes": vm.nodes, "edges": vm.edges}

    def _keep_view_words(a: Any) -> Words:
        return Words(
            f"Keep what the graph shows in {named(title_of(materials().root, a['id']))}?",
            "Keep the view",
            details=detail(title=a.get("title"), summary=a["summary"], why=a.get("why")),
        )

    return grouped(
        "materials",
        [
            ToolSpec(
                "keep_view",
                "Keep what the graph view shows as a material of a work item: its nodes and "
                "edges as tables, the query or steps that showed them, the source and the "
                "revision it was read at, with the selected nodes (or all shown) as anchors. "
                "Use it to keep a query's answer with the work item it was asked for. Give a "
                "one-line summary of what the answer shows. Kept private; the user approves it.",
                keep_view,
                {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "description": "A work item id."},
                        "summary": {"type": "string"},
                        "why": {"type": "string"},
                        "title": {"type": "string", "description": "Default: the query."},
                        "label": {"type": "string", "maxLength": LABEL_MAX},
                    },
                    "required": ["id", "summary"],
                    "additionalProperties": False,
                },
                needs_approval=True,
                words=_keep_view_words,
                effect="write",
            )
        ],
    )
