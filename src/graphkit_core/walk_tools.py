"""The walk tools (qt-graphkit D35, slice 4): a model builds a query in tandem with the person.

The person builds a walk in the backstage window; a model builds the same walk with these
tools. Both go through the view's ``tune``, so each edit, by either, is a step of the same
trail, marked with who made it (``by``: "" the person, ``BY`` a model). A host that knows who
is calling (the app's chat, or an agent through the editor link) passes ``by=""`` and sets
the view's ``driver`` around each call instead. The view shows the results at once in the
plain view, and the backstage window shows the cards, so each sees what the other did.

- ``describe_schema``: what the source holds (labels and their counts; for one label, its
  properties and the steps that leave it, each with its cardinality class).
- ``describe_walk``: the walk in use, how many nodes each ring holds, what caps held back, and
  the last steps of the trail (who made them).
- ``set_walk`` and ``change_walk``: start, replace or end a walk; change one value of it.
- ``walk_templates``, ``use_walk_template``: start from a template.
- ``save_walk_template``: keep the walk as a template (the user approves it).
- ``trace_node``: how a node came to be shown (D35's trace).
- ``describe_open_card``: the card the person has open in the backstage window, its values
  and its guideposts, so a model can follow what they are looking at.

``WALK_PROMPT`` tells a model how to work with them; a host adds it to its system prompt.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from graphkit_core.backstage.graph import EdgeWhy, Why, backstage_graph
from graphkit_core.backstage.guide import guideposts
from graphkit_core.backstage.templates import TemplateStore, bind, template_from
from graphkit_core.backstage.trace import Trace
from graphkit_core.backstage.tuning import Backstage, Tuning, fields
from graphkit_core.perspective.trail import CHAT, Trail
from graphkit_core.schema import Schema
from graphkit_core.tools import ToolSpec, Words, detail, grouped, named

BY = CHAT  # how the trail marks a model's edits when the host does not say who is calling

WALK_PROMPT = """\
A query can be built as a walk, in tandem with the user: a focus (nodes of a label matching \
some property values, or given node ids), then steps out from it, each along one relationship \
type in a direction (out, in or both), optionally keeping one label and capped in how many \
nodes it brings in. What step n reaches is ring n; the view shows the results at once. Start \
with describe_schema to see what exists and describe_walk to see where the walk stands: the \
user may have changed it since you last looked. Prefer a template (walk_templates, \
use_walk_template) and take it further one step at a time with change_walk, checking ring \
sizes after each; a step classed many or huge needs a keep or a small cap. Every edit by \
either of you is in the trail with who made it. trace_node says how a node came to be shown. \
describe_open_card says which card the user has open in the backstage window, with its \
values and the guideposts it offers: look there when they say "this" or "here". When the \
walk answers the question, offer save_walk_template."""

NODE_ID = {"type": "string", "description": "A node id as describe_view or describe_walk give it."}


class WalkView(Protocol):
    """What the walk tools need of a view (qt-graphkit's ``Graphkit`` has all of it)."""

    schema: Schema | None
    walk: Mapping[str, Any] | None
    walk_templates: TemplateStore | None
    open_card: str | None  # the backstage card the person has open (None: none, or no window)

    @property
    def backstage(self) -> Backstage: ...
    @property
    def selected(self) -> list[str]: ...
    @property
    def selected_edges(self) -> list[str]: ...
    @property
    def ring_counts(self) -> list[int]: ...
    @property
    def trail(self) -> Trail: ...

    def tune(self, path: str, value: Any, by: str = "") -> Tuning: ...
    def trace(self, node_id: str) -> Trace | None: ...
    def why(self, node_id: str) -> Why | None: ...
    def edge_why(self, edge_ids: list[str]) -> EdgeWhy | None: ...


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required or [],
        "additionalProperties": False,
    }


def walk_tools(view: WalkView, by: str = BY) -> list[ToolSpec]:
    def schema() -> Schema:
        if view.schema is None:
            raise RuntimeError("the source's schema is not loaded yet; try again shortly")
        return view.schema

    def describe_schema(label: str = "") -> dict[str, Any]:
        s = schema()
        if not label:
            return {
                "labels": [
                    {"label": x.label, "count": x.count}
                    for x in sorted(s.labels, key=lambda x: -x.count)
                ],
                "relationships": sorted({st.relationship for st in s.steps}),
            }
        stats = s.label(label)
        if stats is None:
            raise ValueError(
                f"{label!r}: no such label; labels: {', '.join(x.label for x in s.labels)}"
            )
        return {
            "label": label,
            "count": stats.count,
            "properties": {p.name: p.kind for p in stats.properties},
            "steps": [
                {
                    "relationship": st.relationship,
                    "direction": st.direction,
                    "reaches": dict(st.targets),
                    "class": st.typical,
                    "busiest": st.worst,
                    "edges": st.fan_out.edges,
                }
                for st in s.steps_from(label)
            ],
        }

    def describe_walk(trail: int = 5) -> dict[str, Any]:
        steps = [d for d in view.trail.describe(30) if d["op"] in ("tune", "walk")]
        steps = steps[-trail:] if trail > 0 else []
        return {
            "walk": dict(view.walk) if view.walk is not None else None,
            "ring_counts": view.ring_counts,
            "trail": steps,
        }

    def set_walk(walk: dict[str, Any] | None = None) -> dict[str, Any]:
        view.tune("walk", walk, by=by)
        return describe_walk()

    def change_walk(path: str, value: Any = None) -> dict[str, Any]:
        path = path.removeprefix("walk").lstrip(".")  # "walk.steps[1]" means "steps[1]"
        view.tune(f"walk.{path}" if path else "walk", value, by=by)
        return describe_walk()

    def walk_templates() -> list[dict[str, Any]]:
        store = view.walk_templates
        if store is None:
            return []
        return [t.describe() for t in store.fitting(view.schema)]

    def use_walk_template(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        store = view.walk_templates
        if store is None:
            raise RuntimeError("no walk templates here")
        view.tune("walk", bind(store.load(name), args, view.schema), by=by)
        return describe_walk()

    def save_walk_template(name: str, description: str = "", overwrite: bool = False) -> dict:
        store = view.walk_templates
        if store is None or view.walk is None:
            raise RuntimeError("no walk in use" if view.walk is None else "no place for templates")
        path = store.save(template_from(view.walk, name, description), overwrite)
        return {"saved": path.name}

    def trace_node(node_id: str) -> dict[str, Any]:
        t = view.trace(node_id)
        if t is None:
            raise ValueError(f"{node_id}: not shown")
        return {
            "stops": [
                {
                    k: v
                    for k, v in (
                        ("node", s.node),
                        ("label", s.label),
                        ("type", s.type),
                        ("ring", s.ring),
                        ("via", s.via),
                        ("gap", s.gap or None),
                    )
                    if v not in (None, "")
                }
                for s in t.stops
            ],
            "rules": list(t.why.rules) if t.why is not None else [],
        }

    def describe_open_card() -> dict[str, Any]:
        part = view.open_card
        if not part:
            return {"card": None, "note": "no card is open in the backstage window"}
        state = view.backstage
        chosen = view.selected
        why = view.why(chosen[0]) if chosen else None
        edge = view.edge_why(view.selected_edges) if part == "edge" else None
        g = backstage_graph(state, why)
        title = g.node(part).label if part in g else part
        return {
            "card": part,
            "title": title,
            "values": [
                {
                    k: v
                    for k, v in (
                        ("path", f.path),
                        ("label", f.label),
                        ("kind", f.kind),
                        ("value", f.value),
                        ("range", [f.lo, f.hi] if f.lo is not None and f.hi is not None else None),
                        ("choices", list(f.choices) or None),
                        ("set", None if f.set else False),
                    )
                    if v is not None
                }
                for f in fields(state, part)
            ],
            "guideposts": [
                {
                    k: v
                    for k, v in (
                        ("label", gp.label),
                        ("tip", gp.tip or None),
                        ("goes_to", gp.select),
                        ("path", gp.path),
                        ("value", gp.value if gp.path is not None else None),
                        ("enabled", None if gp.enabled else False),
                    )
                    if v is not None
                }
                for gp in guideposts(state, part, why, edge)
            ],
        }

    walk_schema = {
        "description": "The walk: {focus: {label, where, ids, limit}, steps: [{relationship, "
        "direction, keep, cap}], skip: [node ids]}; left out or null, the walk ends.",
    }

    def _save_walk_template_words(a: Any) -> Words:
        what = "Replace" if a.get("overwrite") else "Save"
        return Words(
            f"{what} the walk template {named(a['name'])}?",
            f"{what} the template",
            details=detail(description=a.get("description")),
        )

    return grouped(
        "walk",
        [
            ToolSpec(
                "describe_schema",
                "What the open source holds: labels with counts and the relationship types; "
                "with a label, its properties (constant, categorical, identifier, varied) and "
                "the steps that leave it, each with the labels it reaches and its cardinality "
                "class (one, optional, few, many, huge).",
                describe_schema,
                _obj({"label": {"type": "string"}}),
                effect="read",
            ),
            ToolSpec(
                "describe_walk",
                "The walk in use, the nodes in each ring of its results, and its last edits "
                "in the trail with who made them (by: chat; none: the user).",
                describe_walk,
                _obj(
                    {
                        "trail": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "How many of the last edits to give (default 5).",
                        }
                    }
                ),
                effect="read",
            ),
            ToolSpec(
                "set_walk",
                "Start or replace the walk (checked against the schema; an error names the "
                "part at fault), or end it with null. The view shows its results.",
                set_walk,
                _obj({"walk": walk_schema}),
                effect="view",
            ),
            ToolSpec(
                "change_walk",
                "Change one value of the walk in use by its path, e.g. steps (the whole list), "
                "steps[1].keep, steps[0].direction, focus.where.name, focus.limit, skip; a null "
                "value takes it away. A changed step keeps what still fits.",
                change_walk,
                _obj({"path": {"type": "string"}, "value": {}}, ["path"]),
                effect="view",
            ),
            ToolSpec(
                "walk_templates",
                "The walk templates that fit the open source: name, description, parameters "
                "with their defaults, and the walk.",
                walk_templates,
                _obj({}),
                effect="read",
            ),
            ToolSpec(
                "use_walk_template",
                "Start a walk from a template, with values for its parameters (the defaults "
                "for those not given).",
                use_walk_template,
                _obj({"name": {"type": "string"}, "args": {"type": "object"}}, ["name"]),
                effect="view",
            ),
            ToolSpec(
                "save_walk_template",
                "Keep the walk in use as a template: the values its focus matches on become "
                "parameters. The user approves it.",
                save_walk_template,
                _obj(
                    {
                        "name": {"type": "string"},
                        "description": {"type": "string"},
                        "overwrite": {"type": "boolean"},
                    },
                    ["name"],
                ),
                needs_approval=True,
                words=_save_walk_template_words,
            ),
            ToolSpec(
                "trace_node",
                "How a shown node came to be shown: back along the walk to its focus (each "
                "stop with its ring and the step that led there), or from the query; and the "
                "rules that matched it.",
                trace_node,
                _obj({"node_id": NODE_ID}, ["node_id"]),
                effect="read",
            ),
            ToolSpec(
                "describe_open_card",
                "The card the user has open in the backstage window (a walk's focus or step, "
                "a stage, a rule, the selected node's Why or edge), with the values it shows "
                "(path, kind, value, range or choices) and its guideposts: ways on (goes_to a "
                "card) and quick settings (a path and value). Walk paths go to change_walk.",
                describe_open_card,
                _obj({}),
                effect="read",
            ),
        ],
    )
