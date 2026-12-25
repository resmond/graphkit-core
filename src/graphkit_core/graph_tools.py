"""The view's tool surface (no Qt): what a model may do to the graph view, and to how it is shown.

Moved from qt-graphkit-app (perspectives step 4, D25). The tools act on a ``View``: anything
with these methods, such as qt-graphkit's ``Graphkit`` facade (the console's ``gk``), so the
chat, the console and scripts change one and the same view. The view records each operation
in its trail.

- ``graph_tools``: describe the view, show, expand, select, read a node, run a named query
  (group ``graph``); read a node's text, and open or close read-only text viewers beside nodes
  (group ``node-text``, ``node_text``; not in the local chat's short list); look at the view
  as a picture (group ``screen``: for models that take images).
- ``perspective_tools``: the perspective language (``VOCABULARY``), use, change, turn and
  frame, the trail and going back.
- ``perspective_file_tools``: saved perspectives (list, read, save). They are files, so over
  the MCP bridge graphkit-core serves them (group ``perspective-files``, one writer); it saves
  what the app last reported showing (``events.perspective``).

``PERSPECTIVE_PROMPT`` tells a model how to use the second group; a host adds it to its
system prompt.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from graphkit_core.model import Graph, Node, brief
from graphkit_core.node_text import NodeText, TextState, TextUnavailable
from graphkit_core.perspective import (
    VIEWPOINTS,
    VOCABULARY,
    Camera,
    Looks,
    Perspective,
    PerspectiveError,
    parse,
)
from graphkit_core.perspective.store import PerspectiveStore
from graphkit_core.perspective.trail import Trail
from graphkit_core.perspective.write import camera_dict, to_dict
from graphkit_core.tools import Picture, ToolSpec, Words, detail, grouped, named

PERSPECTIVE_PROMPT = """\
How the graph is shown is a perspective: a named recipe with rules that set each node's form \
(dot, name, name-type, card), outline, colours, opacity, depth, scale and desaturation, and each \
edge's colour, line style and opacity (rules are order-free: the most specific wins); rule sets, \
one per intent the user chooses from, whose composite rules present a set of nodes as one box \
(they run with no model in the loop; near_misses lists the cases they nearly fit, for review); \
interest tiers (focus, context, background) measured from a \
focus; an arrangement that places nodes in three dimensions (axes bound to a rank along edge \
types, a band by a property, or a measure); and a camera. perspective_vocabulary lists every \
key and value. describe_perspective shows the one in use and the trail of steps so far. \
change_perspective edits it in place (add or remove rules, set or remove a section); an error \
names the key at fault, so correct it and call again. turn_view pivots the camera, frame fits \
nodes in the view, trail_back undoes steps. When the user likes what they see, offer \
save_perspective with a short name and tags (the user approves it)."""

NODE_ID = {
    "type": "string",
    "description": "A node id as shown by describe_view, or a key the source knows without "
    "its type (a codegraph uid from a run record or an anchor).",
}
SECTIONS = ("selection", "interest", "arrangement", "camera")


class View(Protocol):
    """What the tools need of a view (qt-graphkit's ``Graphkit`` has all of it)."""

    @property
    def graph(self) -> Graph: ...
    @property
    def selected(self) -> list[str]: ...
    @property
    def perspective(self) -> Perspective | None: ...
    @property
    def looks(self) -> Looks | None: ...
    @property
    def camera(self) -> Camera | None: ...
    @property
    def trail(self) -> Trail: ...

    def describe_source(self) -> Any: ...  # a SourceDescription, or None
    def node(self, node_id: str) -> Node: ...
    def show(self, *seeds: str, replace: bool = True, **kwargs: Any) -> list[str]: ...
    def expand(self, node_id: str) -> Any: ...
    def select(self, *node_ids: str, replace: bool = True) -> None: ...
    def query(self, name: str, **params: Any) -> list[str]: ...
    def use(self, perspective: Any, *, fetch: bool = True, **params: Any) -> Looks: ...
    def viewpoint(self, name: str) -> bool: ...
    def pivot(self, yaw: float = 0.0, pitch: float = 0.0) -> bool: ...
    def frame(self, *node_ids: str) -> None: ...
    def back(self, steps: int = 1) -> Any: ...
    def text_state(self, node_id: str) -> TextState: ...
    def node_text(self, node_id: str) -> NodeText: ...
    def show_text(  # id -> why not, for those not; inside: in the node, not beside it
        self, *node_ids: str, inside: bool | None = None
    ) -> dict[str, str]: ...
    def hide_text(self, *node_ids: str) -> None: ...  # none given: every viewer
    def screenshot(self, max_side: int = 1280) -> bytes: ...  # the view as PNG


def _obj(props: dict[str, Any], required: Sequence[str] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": False,
    }


def graph_tools(view: View) -> list[ToolSpec]:
    def describe_view(limit: int = 50) -> dict[str, Any]:
        nodes = list(view.graph.nodes.values())
        source = view.describe_source()
        return {
            "source": source.name if source else None,
            "named_queries": [
                {"name": q.name, "params": list(q.params), "doc": q.doc}
                for q in (source.queries if source else ())
            ],
            "shown": len(nodes),
            "selected": view.selected,
            "perspective": view.perspective.name if view.perspective else None,
            "nodes": [{"id": n.id, "type": n.type, "label": n.label} for n in nodes[:limit]],
        }

    def show(node_id: str) -> list[str]:
        return view.show(node_id, depth=1)

    def expand(node_id: str) -> dict[str, Any]:
        e = view.expand(node_id)
        return {"added": list(e.added), "more_waiting": e.truncated, "remaining": e.remaining}

    def select(node_ids: list[str]) -> list[str]:
        view.select(*node_ids)
        return view.selected

    def node(node_id: str) -> dict[str, Any]:
        n = view.node(node_id)
        props = {k: brief(v) for k, v in n.properties.items()}  # a prompt has no room for all
        out = {"id": n.id, "type": n.type, "label": n.label, "properties": props}
        overlay_of = getattr(view, "overlay_of", None)  # a view showing results (D26)
        extra = overlay_of(node_id) if overlay_of is not None else {}
        if extra:
            out["overlay"] = dict(extra)
        return out

    def query_names(schema: Mapping[str, Any]) -> Mapping[str, Any]:
        """The open source's named queries as the name's enum (none open: any name)."""
        source = view.describe_source()
        names = [q.name for q in source.queries] if source else []
        if not names:
            return schema
        props = dict(schema["properties"])
        props["name"] = {**props["name"], "enum": names}
        return {**schema, "properties": props}

    def query(name: str, params: dict[str, Any] | None = None) -> list[str]:
        return view.query(name, **(params or {}))

    def read_text(node_id: str) -> dict[str, Any]:
        state = view.text_state(node_id)
        if not state.available:
            raise TextUnavailable(state.reason or f"{node_id}: this node has no text")
        t = view.node_text(node_id)
        return {"where": t.where, "lines": t.lines, "markdown": t.markdown}

    def show_text(node_ids: list[str], inside: bool | None = None) -> dict[str, Any]:
        refused = view.show_text(*node_ids, **({} if inside is None else {"inside": inside}))
        return {"shown": [i for i in node_ids if i not in refused], "not_shown": refused}

    def hide_text(node_ids: list[str] | None = None) -> str:
        view.hide_text(*(node_ids or []))
        return "hidden"

    def look_at_view(max_side: int = 1280) -> Picture:
        png = view.screenshot(max(200, min(max_side, 1568)))
        shown = len(view.graph.nodes)
        p = view.perspective.name if view.perspective else "the plain look"
        return Picture(png, note=f"The graph view now: {shown} nodes shown, {p}.")

    return (
        grouped(
            "graph",
            [
                ToolSpec(
                    "describe_view",
                    "What the graph view shows now: the open source, its named queries, the shown "
                    "nodes (up to limit), the selection and the perspective in use.",
                    describe_view,
                    _obj({"limit": {"type": "integer", "minimum": 1}}),
                ),
                ToolSpec(
                    "show",
                    "Show a node and its neighbours, replacing what is shown.",
                    show,
                    _obj({"node_id": NODE_ID}, ["node_id"]),
                    effect="view",
                ),
                ToolSpec(
                    "expand",
                    "Add the next batch of a shown node's neighbours.",
                    expand,
                    _obj({"node_id": NODE_ID}, ["node_id"]),
                    effect="view",
                ),
                ToolSpec(
                    "select",
                    "Select these nodes in the view (the user sees them highlighted).",
                    select,
                    _obj({"node_ids": {"type": "array", "items": NODE_ID}}, ["node_ids"]),
                    effect="view",
                ),
                ToolSpec(
                    "node",
                    "A shown node's type, label and properties, and its overlay values when "
                    "results are shown (a model job's answers, named by job, with the review "
                    "state; stale when judged at another revision).",
                    node,
                    _obj({"node_id": NODE_ID}, ["node_id"]),
                ),
                ToolSpec(
                    "query",
                    "Run one of the source's named queries (see describe_view) and show the "
                    "result.",
                    query,
                    _obj({"name": {"type": "string"}, "params": {"type": "object"}}, ["name"]),
                    live=query_names,
                    effect="view",
                ),
            ],
        )
        + grouped(
            "node-text",
            [
                ToolSpec(
                    "read_text",
                    "A shown node's text as Markdown (e.g. a function's source, numbered, at the "
                    "revision the graph was read at). Most nodes have none.",
                    read_text,
                    _obj({"node_id": NODE_ID}, ["node_id"]),
                ),
                ToolSpec(
                    "show_text",
                    "Open a read-only text viewer beside each of these nodes, so the user sees "
                    "their text in the graph; not_shown says why for nodes without text. "
                    "inside: true draws the text in the node itself, false beside it (left "
                    "out: the user's choice).",
                    show_text,
                    _obj(
                        {
                            "node_ids": {"type": "array", "items": NODE_ID},
                            "inside": {"type": "boolean"},
                        },
                        ["node_ids"],
                    ),
                    effect="view",
                ),
                ToolSpec(
                    "hide_text",
                    "Close the text viewers of these nodes (none given: all of them).",
                    hide_text,
                    _obj({"node_ids": {"type": "array", "items": NODE_ID}}),
                    effect="view",
                ),
            ],
        )
        + grouped(
            "screen",
            [
                ToolSpec(
                    "look_at_view",
                    "A picture of the graph view as the user sees it now (PNG, longest side "
                    "max_side pixels). Use it to check a layout, a perspective or a text viewer; "
                    "each picture costs about a thousand or more tokens, so not after every step.",
                    look_at_view,
                    _obj({"max_side": {"type": "integer", "minimum": 200}}),
                ),
            ],
        )
    )


KEPT_SHOWN = 20  # a perspective's own node ids in a summary, at most


def summary(view: View) -> dict[str, Any]:
    """The perspective in use, briefly: its file form, the tiers and the relation planes."""
    p, looks = view.perspective, view.looks
    if p is None or looks is None:
        return {"perspective": None}
    out: dict[str, Any] = {"perspective": to_dict(p, view.camera)}
    kept = p.selection.nodes if p.selection is not None else ()
    if len(kept) > KEPT_SHOWN:  # briefly: the ids are in the file, and in the view
        some = {**out["perspective"]["selection"], "nodes": list(kept[:KEPT_SHOWN])}
        out["perspective"]["selection"] = some
        out["nodes_left_out_here"] = len(kept) - KEPT_SHOWN
    tiers = Counter(lk.tier for lk in looks.nodes.values() if lk.tier)
    if tiers:
        out["tiers"] = dict(tiers)
        out["focus"] = list(looks.focus)
    forms = Counter(lk.form for lk in looks.nodes.values())
    out["forms"] = dict(forms)
    if looks.arranged:
        out["planes"] = dict(looks.planes)
    return out


def edited(
    current: Mapping[str, Any] | None,
    name: str | None = None,
    add_rules: Sequence[Mapping[str, Any]] = (),
    remove_rules: Sequence[int] = (),
    set_sections: Mapping[str, Any] | None = None,
    remove_sections: Sequence[str] = (),
) -> Perspective:
    """A perspective's dict form with these edits, parsed (so errors name the key at fault)."""
    data = dict(current or {"name": "untitled"})
    rules = list(data.get("rules", []))
    for i in sorted(set(remove_rules), reverse=True):
        if not 0 <= i < len(rules):
            raise PerspectiveError(f"remove_rules: no rule {i}; rules are 0 to {len(rules) - 1}")
        del rules[i]
    rules += [dict(r) for r in add_rules]
    data["rules"] = rules
    for k in remove_sections:
        data.pop(k, None)
    for k, v in (set_sections or {}).items():
        if k not in SECTIONS:
            raise PerspectiveError(f"set_sections.{k}: one of {', '.join(SECTIONS)}")
        data[k] = v
    if name:
        data["name"] = name
    return parse(data)


def perspective_tools(
    view: View, store: Callable[[], PerspectiveStore | None] = lambda: None
) -> list[ToolSpec]:
    def perspective_vocabulary() -> Mapping[str, Any]:
        return VOCABULARY

    def describe_perspective(trail: int = 10) -> dict[str, Any]:
        return {**summary(view), "trail": view.trail.describe(trail)}

    def use_perspective(
        perspective: dict[str, Any] | None = None,
        saved: str = "",
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if perspective is not None and saved:
            raise ValueError("give perspective or saved, not both")
        if saved:
            s = store()
            if s is None:
                raise RuntimeError("no place for saved perspectives is set")
            chosen: Any = s.load(saved)
        else:
            chosen = perspective  # a dict, or None: back to the types' styles
        view.use(chosen, **(params or {}))
        return summary(view)

    def change_perspective(
        add_rules: list[dict[str, Any]] | None = None,
        remove_rules: list[int] | None = None,
        set_sections: dict[str, Any] | None = None,
        remove_sections: list[str] | None = None,
        name: str = "",
    ) -> dict[str, Any]:
        current = to_dict(view.perspective, view.camera) if view.perspective else None
        p = edited(
            current, name, add_rules or (), remove_rules or (), set_sections, remove_sections or ()
        )
        before = view.perspective.selection if view.perspective else None
        view.use(p, fetch=p.selection != before)  # fetch again only for a new selection
        return summary(view)

    def turn_view(viewpoint: str = "", yaw: float = 0.0, pitch: float = 0.0) -> dict[str, Any]:
        if viewpoint and (yaw or pitch):
            raise ValueError("give a viewpoint or yaw / pitch, not both")
        ok = view.viewpoint(viewpoint) if viewpoint else view.pivot(yaw, pitch)
        if not ok:
            raise RuntimeError(
                "the perspective in use arranges nothing; set_sections an arrangement first"
            )
        return {"camera": camera_dict(view.camera or Camera())}

    def frame(node_ids: list[str] | None = None) -> str:
        view.frame(*(node_ids or ()))
        return "framed"

    def trail_back(steps: int = 1) -> dict[str, Any]:
        view.back(steps)
        return {**summary(view), "trail": view.trail.describe(5)}

    params = {"type": "object", "description": "Values for the perspective's parameters."}
    sections = {
        "type": "object",
        "description": "Sections to set, each replacing the one there: "
        + ", ".join(SECTIONS)
        + " (see perspective_vocabulary).",
    }
    return grouped(
        "perspective",
        [
            ToolSpec(
                "perspective_vocabulary",
                "Every key and value a perspective may use: channels, matches, interest, "
                "arrangement, camera; and what is not supported yet.",
                perspective_vocabulary,
                _obj({}),
            ),
            ToolSpec(
                "describe_perspective",
                "The perspective in use (as its file form, with the camera where the view is "
                "turned), the nodes per tier and form, the relation planes, and the last steps "
                "of the trail.",
                describe_perspective,
                _obj({"trail": {"type": "integer", "minimum": 0}}),
            ),
            ToolSpec(
                "use_perspective",
                "Show the graph under a whole perspective (its file form as an object) or a "
                "saved one by name; neither: back to the plain look. A selection in it runs "
                "its named query.",
                use_perspective,
                _obj(
                    {
                        "perspective": {"type": "object"},
                        "saved": {"type": "string"},
                        "params": params,
                    }
                ),
                effect="view",
            ),
            ToolSpec(
                "change_perspective",
                "Edit the perspective in use: remove rules by index, add rules (each {match, "
                "channel = value...}; later rules win), set or remove sections, rename it.",
                change_perspective,
                _obj(
                    {
                        "add_rules": {"type": "array", "items": {"type": "object"}},
                        "remove_rules": {
                            "type": "array",
                            "items": {"type": "integer", "minimum": 0},
                        },
                        "set_sections": sections,
                        "remove_sections": {
                            "type": "array",
                            "items": {"type": "string", "enum": list(SECTIONS)},
                        },
                        "name": {"type": "string"},
                    }
                ),
                effect="view",
            ),
            ToolSpec(
                "turn_view",
                "Turn an arranged view: to a named viewpoint ("
                + ", ".join(VIEWPOINTS)
                + "), or by yaw / pitch degrees about the focus.",
                turn_view,
                _obj(
                    {
                        "viewpoint": {"type": "string", "enum": list(VIEWPOINTS)},
                        "yaw": {"type": "number"},
                        "pitch": {"type": "number"},
                    }
                ),
                effect="view",
            ),
            ToolSpec(
                "frame",
                "Fit these nodes in the view (none: everything shown).",
                frame,
                _obj({"node_ids": {"type": "array", "items": NODE_ID}}),
                effect="view",
            ),
            ToolSpec(
                "trail_back",
                "Undo the last steps of the trail: the perspective, camera and selection go "
                "back to how they were (the nodes loaded stay).",
                trail_back,
                _obj({"steps": {"type": "integer", "minimum": 1}}),
                effect="view",
            ),
        ],
    )


def perspective_file_tools(
    store: Callable[[], PerspectiveStore | None],
    current: Callable[[], tuple[Perspective | None, Camera | None]],
    steps: Callable[[], int] = lambda: 0,
) -> list[ToolSpec]:
    """Saved perspectives. ``current`` gives the perspective shown now and the camera; the app
    reads its view, graphkit-core what the app last reported."""

    def _store() -> PerspectiveStore:
        s = store()
        if s is None:
            raise RuntimeError("no place for saved perspectives is set")
        return s

    def list_perspectives() -> list[dict[str, Any]]:
        s = store()
        return s.entries() if s is not None else []

    def read_perspective(name: str) -> dict[str, Any]:
        return to_dict(_store().load(name), chosen=True)

    def save_perspective(
        name: str, description: str = "", tags: list[str] | None = None, overwrite: bool = False
    ) -> dict[str, Any]:
        perspective, camera = current()
        if perspective is None:
            raise RuntimeError("no perspective is shown: nothing to save")
        path = _store().save(perspective, camera, name, description or None, tags, overwrite)
        return {"saved": path.name, "steps_in_trail": steps()}

    def _save_perspective_words(a: Any) -> Words:
        s, name = _store(), a["name"]
        there = s.path(name).exists()
        more = list(detail(description=a.get("description"), tags=a.get("tags")))
        if there and a.get("overwrite"):
            return Words(
                f"Replace the perspective {named(name)}?",
                "Replace it",
                "Keep the old one",
                (*more, "The one saved under this name now is lost."),
            )
        if there:
            more.append("There is one with this name, and this call may not replace it.")
        return Words(
            f"Save the perspective {named(name)}?", "Save the perspective", details=tuple(more)
        )

    return grouped(
        "perspective-files",
        [
            ToolSpec(
                "list_perspectives",
                "The saved perspectives: file name, name, description, tags.",
                list_perspectives,
                _obj({}),
            ),
            ToolSpec(
                "read_perspective",
                "A saved perspective in its file form (an object use_perspective takes).",
                read_perspective,
                _obj({"name": {"type": "string", "description": "Its file name."}}, ["name"]),
            ),
            ToolSpec(
                "save_perspective",
                "Save the perspective shown in the graph view, with the camera where the view "
                "is turned, under a name, description and tags. The user approves it.",
                save_perspective,
                _obj(
                    {
                        "name": {"type": "string"},
                        "description": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "overwrite": {"type": "boolean"},
                    },
                    ["name"],
                ),
                needs_approval=True,
                words=_save_perspective_words,
            ),
        ],
    )


class Revealer(Protocol):
    """What ``reveal_tools`` needs: a Revelation-renderer showing some code (D66), such as the
    app's pane. ``reveal`` sets what is given (None: as it is) and returns what is shown."""

    def reveal(
        self,
        addresses: Sequence[str] | None = None,
        tense: str | None = None,
        trail: bool | None = None,
    ) -> dict[str, Any]: ...


def reveal_tools(revealer: Callable[[], Revealer | None]) -> list[ToolSpec]:
    """The ``reveal`` tool (D66, group ``revelation``): one interface for the app, walkthroughs
    and agents. ``revealer()``: the renderer showing code now (None: none is)."""

    def reveal(
        addresses: list[str] | None = None, tense: str | None = None, trail: bool | None = None
    ) -> dict[str, Any]:
        r = revealer()
        if r is None:
            return {"error": "no code is shown: choose a rule set that proposes a change"}
        return r.reveal(addresses, tense, trail)

    return grouped(
        "revelation",
        [
            ToolSpec(
                "reveal",
                "The Revelation-renderer, the code pane beside the graph: emphasise spans of "
                "the code shown (addresses: span:<id> with a block's or statement's id as the "
                "graph has it, e.g. span:body-7; span:<file>#L5-L11 for lines; "
                "span:<file>#L6:42-80 for characters; an empty list clears), set the tense "
                "of a change (proposal: the code as it is, a trail to where it would go; "
                "history: the code after the change, a trail from where it was), and show "
                "or hide the trail. Leave out what should stay; returns what is shown.",
                reveal,
                _obj(
                    {
                        "addresses": {"type": "array", "items": {"type": "string"}},
                        "tense": {"type": "string", "enum": ["proposal", "history"]},
                        "trail": {"type": "boolean"},
                    }
                ),
                effect="view",
            )
        ],
    )
