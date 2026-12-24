"""A perspective back to its file form: ``to_dict`` (what ``parse`` reads) and ``dumps`` (TOML).

Saving keeps what was worked out in a session: the perspective as it now stands, with the
camera where the view was turned to. Parameters are saved filled in (their values become the
defaults), so a saved perspective shows the same thing when it is opened again.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from graphkit_core.perspective.arrange import ROWS, SPACING, Axis
from graphkit_core.perspective.camera import DISTANCE, Camera
from graphkit_core.perspective.format import Perspective, Rule, RuleSet


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def _axis(ax: Axis) -> dict[str, Any]:
    if ax.kind == "rank":
        of = ax.of[0] if len(ax.of) == 1 else list(ax.of)
        return {"rank": of, **({"reverse": True} if ax.reverse else {})}
    if ax.kind == "band":
        return {"band": ax.of, **({"segments": ax.segments} if ax.segments else {})}
    if ax.unit is not None:
        return {"measure": ax.of, "unit": ax.unit}
    return {"measure": ax.of, "steps": ax.steps}


def camera_dict(camera: Camera) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if camera.viewpoint is not None:
        out["viewpoint"] = camera.viewpoint
    else:
        out["yaw"] = round(camera.yaw, 3)
        out["pitch"] = round(camera.pitch, 3)
    if camera.projection != "orthographic":
        out["projection"] = camera.projection
        if camera.distance != DISTANCE:
            out["distance"] = camera.distance
    if camera.target != "focus":
        out["target"] = camera.target if isinstance(camera.target, str) else list(camera.target)
    if not camera.fade_end_on:
        out["fade_end_on"] = False
    return out


def to_dict(
    perspective: Perspective, camera: Camera | None = None, chosen: bool = False
) -> dict[str, Any]:
    """The dict form of ``perspective`` (``parse`` reads it back); ``camera`` replaces the
    perspective's own (where the view was turned to). ``chosen``: with the rule set that is
    chosen, as a saved file keeps it (D77)."""
    p = perspective
    out: dict[str, Any] = {"name": p.name}
    if p.description:
        out["description"] = p.description
    if p.provenance:
        out["from"] = p.provenance
    if p.tags:
        out["tags"] = list(p.tags)
    if chosen and p.chosen is not None:
        out["chosen"] = p.chosen
    if p.params:
        out["params"] = _plain(p.params)
    if p.selection is not None:
        sel: dict[str, Any] = {}
        if p.selection.query is not None:
            sel["query"] = p.selection.query
            if p.selection.args:
                sel["args"] = _plain(p.selection.args)
        elif p.selection.nodes:
            sel["nodes"] = list(p.selection.nodes)
            if p.selection.source:
                sel["source"] = p.selection.source
        else:
            sel["lenses"] = list(p.selection.lenses)
            if p.selection.combine != "all":
                sel["combine"] = p.selection.combine
        out["selection"] = sel
    if p.interest is not None:
        i = p.interest
        interest: dict[str, Any] = {"focus": i.focus if isinstance(i.focus, str) else list(i.focus)}
        if i.follow is not None:
            interest["follow"] = list(i.follow)
        interest |= {"direction": i.direction, "context": i.context}
        out["interest"] = interest
    if p.arrangement is not None:
        a = p.arrangement
        arr: dict[str, Any] = {k: _axis(ax) for k, ax in a.axes.items()}
        if a.spread != "y":
            arr["spread"] = a.spread
        spacing = {k: v for k, v in a.spacing.items() if v != SPACING[k]}
        if spacing:
            arr["spacing"] = spacing
        if a.rows != ROWS:
            arr["rows"] = a.rows
        if a.room is not None:
            arr["room"] = a.room
        out["arrangement"] = arr
    if p.pose is not None:
        out["pose"] = p.pose.to_dict()
    if p.nest is not None:
        out["nest"] = p.nest.to_dict()
    composed = p.arrangement is not None or p.pose is not None or p.nest is not None
    cam = camera or p.camera
    if cam is not None and (composed or p.camera is not None):
        out["camera"] = camera_dict(cam)
    if p.rules:
        out["rules"] = [_rule(r) for r in p.rules]
    if p.rule_sets:
        out["rule_sets"] = [_rule_set(s) for s in p.rule_sets]
    if p.composites:
        out["compose"] = [c.to_dict() for c in p.composites]
    return out


def _rule(r: Rule) -> dict[str, Any]:
    out = {"match": _plain(r.match), **_plain(r.set)}
    if r.provenance:
        out["from"] = r.provenance
    return out


def _rule_set(s: RuleSet) -> dict[str, Any]:
    out: dict[str, Any] = {"name": s.name}
    if s.title and s.title != s.name:
        out["title"] = s.title
    if s.intent:
        out["intent"] = s.intent
    if s.applies_to:
        out["applies_to"] = list(s.applies_to)
    if s.provenance:
        out["from"] = s.provenance
    if s.layer != "intent":
        out["layer"] = s.layer
    if s.rules:
        out["rules"] = [_rule(r) for r in s.rules]
    if s.compose:
        out["compose"] = list(s.compose)
    if s.propose is not None:
        out["propose"] = _plain(s.propose)
    return out


_BARE = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(k: str) -> str:
    return k if _BARE.match(k) else json.dumps(k, ensure_ascii=False)


def _value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)  # a TOML basic string
    if isinstance(v, Mapping):
        return "{ " + ", ".join(f"{_key(k)} = {_value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list | tuple):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    raise TypeError(f"cannot write {type(v).__name__} to TOML")


def dumps(data: Mapping[str, Any]) -> str:
    """TOML for a perspective's dict form: plain keys first, then a table per section, then
    one ``[[rules]]`` table per rule."""
    head, tables, arrays = [], [], []
    for k, v in data.items():
        if isinstance(v, Mapping):
            body = "\n".join(f"{_key(x)} = {_value(y)}" for x, y in v.items())
            tables.append(f"[{_key(k)}]\n{body}")
        elif isinstance(v, list) and v and all(isinstance(x, Mapping) for x in v):
            for item in v:
                body = "\n".join(f"{_key(x)} = {_value(y)}" for x, y in item.items())
                arrays.append(f"[[{_key(k)}]]\n{body}")
        else:
            head.append(f"{_key(k)} = {_value(v)}")
    return "\n\n".join(["\n".join(head), *tables, *arrays]) + "\n"
