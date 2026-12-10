"""Guideposts: the buttons a backstage window offers around the selected part (D33).

Two kinds, as plain data a window turns into buttons:

- **Ways on** (``select``): the stage before and after in the chain, the rules of the Rules
  stage, the rule a Why card names; choosing one selects that part.
- **Quick settings** (``path`` and ``value``), where a few choices say most: a rule's emphasis,
  the face a pose puts its focus on, the pace of the change steps. Choosing one is a tuning.
- **Walk moves** (D35), also tunings: start a walk from a template, from the node selected in
  the view or from a label; from the last card, the steps the schema says lead on (each with
  its cardinality class); on a step, reverse it, keep only one label, or take it away; end
  the walk.
- **Edge moves** (D37), on the Edge card of an edge selected in the main view: walk along its
  relationship (from its source, back from its target, or on from the walk's last step when
  it fits), the rule for its type (go to it, or add one), and hide its type.

Each is offered only where it applies, and a setting already in effect is shown, not offered.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from graphkit_core.backstage.graph import ARROWS, EdgeWhy, Why, backstage_graph, rule_label
from graphkit_core.backstage.templates import TemplateError, bind
from graphkit_core.backstage.tuning import Backstage, reach, value_at
from graphkit_core.perspective.compose import FACES
from graphkit_core.schema import WalkError, parse_walk, step_options

EMPHASIS_LABELS = {
    "strong": "Strong border",
    "halo": "Halo",
    "dashed": "Dashed border",
    "bold": "Bold name",
    "none": "No emphasis",
}
PACES = {"Brisk": (300, 400, 300), "Calm": (1000, 1000, 1000)}
NEXT_STEPS = 5  # steps offered from the last card of a walk
START_LABELS = 3  # labels offered to start a walk from
TEMPLATES = 4  # templates offered to start a walk from (those that fit the schema)
HIDDEN = 0.06  # the opacity "hide this type" gives: faint, still there to find


@dataclass(frozen=True)
class Guidepost:
    key: str
    label: str
    tip: str = ""
    enabled: bool = True
    select: str | None = None  # a way on: the part to select
    path: str | None = None  # a quick setting: the value to tune
    value: Any = None

    @property
    def is_setting(self) -> bool:
        return self.path is not None


def _go(part: str, label: str, tip: str = "") -> Guidepost:
    return Guidepost(f"go:{part}", label, tip, select=part)


def _set(path: str, value: Any, label: str, tip: str, current: Any) -> Guidepost:
    return Guidepost(
        f"set:{path}={json.dumps(value)}",
        label,
        tip if value != current else f"{tip} (in effect)",
        enabled=value != current,
        path=path,
        value=value,
    )


def guideposts(
    state: Backstage, part: str, why: Why | None = None, edge: EdgeWhy | None = None
) -> list[Guidepost]:
    """The guideposts for the selected ``part`` of the backstage graph."""
    if part == "edge":
        return _edge_posts(state, edge) if edge is not None else []
    g = backstage_graph(state, why)
    if part not in g:
        return []
    out: list[Guidepost] = []
    then = {e.source: e.target for e in g.edges.values() if e.type == "THEN"}
    before = {b: a for a, b in then.items()}
    p = state.perspective or {}
    rules = p.get("rules") or []
    if part.startswith(("stage:", "walk:")):
        if part in before:
            out.append(_go(before[part], f"← {g.node(before[part]).label}", "the stage before"))
        if part in then:
            out.append(_go(then[part], f"{g.node(then[part]).label} →", "the stage after"))
    if part == "stage:rules" and rules:
        out.append(_go("rule:0", "First rule", rule_label(0, rules[0])))
    if part.startswith("rule:"):
        k = int(part.split(":", 1)[1])
        out.append(_go("stage:rules", "↑ Rules", "all the rules, later ones overriding"))
        if k > 0:
            out.append(_go(f"rule:{k - 1}", f"← #{k - 1}", rule_label(k - 1, rules[k - 1])))
        if k + 1 < len(rules):
            out.append(_go(f"rule:{k + 1}", f"#{k + 1} →", rule_label(k + 1, rules[k + 1])))
        if 0 <= k < len(rules) and "edge" not in (rules[k].get("match") or {}):
            now = rules[k].get("emphasis", "none")
            for value, label in EMPHASIS_LABELS.items():
                out.append(
                    _set(
                        f"rules[{k}].emphasis", value, label, "how the matched nodes stand out", now
                    )
                )
    if part == "why" and why is not None:
        for k in why.rules:
            if 0 <= k < len(rules):
                out.append(_go(f"rule:{k}", f"Rule #{k}", rule_label(k, rules[k])))
        if why.port and "stage:shape" in g:
            out.append(_go("stage:shape", f"Port {why.port}", "the pose it stands in"))
    if part == "stage:shape" and "pose" in p:
        now = value_at(state, "pose.face")
        for face in FACES:
            out.append(_set("pose.face", face, f"Focus {face}", "the face the focus takes", now))
    out += _walk_posts(state, part, why, g)
    if part == "stage:steps":
        now = tuple(state.settings.phase_ms)
        for name, ms in PACES.items():
            out.append(
                Guidepost(
                    f"pace:{name}",
                    name,
                    f"out, move, in: {', '.join(str(m) for m in ms)} ms"
                    + (" (in effect)" if ms == now else ""),
                    enabled=ms != now,
                    path="view.steps",
                    value={"out": ms[0], "move": ms[1], "in": ms[2]},
                )
            )
    return out


def _walk_posts(state: Backstage, part: str, why: Why | None, g) -> list[Guidepost]:
    out: list[Guidepost] = []
    schema = state.schema
    if part == "stage:query" and state.walk is None:
        for t in state.templates[:TEMPLATES]:  # a walk most often starts from a template
            try:
                walk = bind(t, schema=schema)
            except TemplateError:
                continue
            out.append(
                Guidepost(
                    f"walk:template:{t.name}",
                    f"Template: {t.name}",
                    t.description or "a walk from this template, then taken further",
                    path="walk",
                    value=walk,
                )
            )
        if why is not None:
            start = {"focus": {"ids": [why.node]}, "steps": []}
            out.append(
                Guidepost(
                    "walk:start",
                    f"Walk from {why.label}",
                    "a walk out from the node selected in the view",
                    path="walk",
                    value=start,
                )
            )
        if schema is not None:
            for x in sorted(schema.labels, key=lambda x: (-x.count, x.label))[:START_LABELS]:
                out.append(
                    Guidepost(
                        f"walk:label:{x.label}",
                        f"Walk: {x.label}",
                        f"a walk from {x.label} nodes ({x.count:,})",
                        path="walk",
                        value={"focus": {"label": x.label}, "steps": []},
                    )
                )
        return out
    if state.walk is None or not part.startswith("walk:"):
        return out
    steps = list(state.walk.get("steps") or [])
    last = "walk:focus" if not steps else f"walk:step:{len(steps) - 1}"
    if part == last and schema is not None:
        try:
            walk = parse_walk(state.walk)
        except WalkError:
            walk = None
        for o in step_options(walk, schema)[:NEXT_STEPS] if walk else []:
            new = {"relationship": o.relationship, "direction": o.direction}
            out.append(
                Guidepost(
                    f"walk:add:{o.relationship}:{o.direction}",
                    f"+ {o.relationship} {ARROWS[o.direction]} ({o.typical})",
                    f"{o.label} {o.relationship} {o.direction}: {o.fan_out.edges:,} edges; "
                    f"busiest node {o.fan_out.max:,} ({o.worst})",
                    path="walk.steps",
                    value=[*steps, new],
                )
            )
    if part.startswith("walk:step:"):
        k = int(part.rsplit(":", 1)[1])
        s = steps[k]
        flip = {"out": "in", "in": "out", "both": "both"}[s.get("direction", "out")]
        if flip != s.get("direction", "out"):
            out.append(
                Guidepost(
                    f"walk:reverse:{k}",
                    "Reverse",
                    f"{s['relationship']} the other way",
                    path=f"walk.steps[{k}].direction",
                    value=flip,
                )
            )
        labels = sorted(reach(state, k))
        if len(labels) > 1:
            for x in labels:
                if x != s.get("keep"):
                    out.append(
                        Guidepost(
                            f"walk:keep:{k}:{x}",
                            f"Only {x}",
                            f"keep only {x} nodes from this step",
                            path=f"walk.steps[{k}].keep",
                            value=x,
                        )
                    )
        out.append(
            Guidepost(
                f"walk:drop:{k}",
                "− Step" if k == len(steps) - 1 else "− Steps from here",
                "take this step (and those after it) away",
                path="walk.steps",
                value=steps[:k],
            )
        )
    if part == "walk:focus":
        out.append(
            Guidepost(
                "walk:end", "End walk", "back to the view without a walk", path="walk", value=None
            )
        )
    return out


def _edge_posts(state: Backstage, edge: EdgeWhy) -> list[Guidepost]:
    """Walk along the edge's relationship, its type's rule, hide its type (D37)."""
    out: list[Guidepost] = []
    t, schema = edge.type, state.schema

    def walk_post(key: str, label: str, tip: str, value: dict) -> None:
        if schema is not None and all(x.relationship != t for x in schema.steps):
            return  # a relationship the source does not have
        try:
            parse_walk(value, schema)
        except WalkError:
            return  # the schema has no such step: not offered
        out.append(Guidepost(key, label, tip, path="walk", value=value))

    if state.walk is not None and schema is not None:
        try:
            walk = parse_walk(state.walk)
        except WalkError:
            walk = None
        steps = list(state.walk.get("steps") or [])
        ways: set[str] = set()
        for o in step_options(walk, schema) if walk else []:  # busiest first
            if o.relationship == t and o.direction not in ways:  # one per way, from any label
                ways.add(o.direction)
                walk_post(
                    f"edge:walk:on:{o.direction}",
                    f"+ {t} {ARROWS[o.direction]} ({o.typical})",
                    f"the walk goes on along {t}",
                    {
                        **state.walk,
                        "steps": [*steps, {"relationship": t, "direction": o.direction}],
                    },
                )
    known = {x.label for x in schema.labels} if schema is not None else set()

    def focus(node: str, label: str) -> dict:
        # its label too, when the schema knows it, so the walk can offer the steps after
        return {"label": label, "ids": [node]} if label in known else {"ids": [node]}

    walk_post(
        "edge:walk:from",
        f"Walk {t} → from {edge.source_label}",
        f"a walk out from {edge.source_label} along {t}",
        {
            "focus": focus(edge.source, edge.source_type),
            "steps": [{"relationship": t, "direction": "out"}],
        },
    )
    walk_post(
        "edge:walk:to",
        f"Walk {t} ← to {edge.target_label}",
        f"a walk back from {edge.target_label} along {t}: what else leads there",
        {
            "focus": focus(edge.target, edge.target_type),
            "steps": [{"relationship": t, "direction": "in"}],
        },
    )
    p = state.perspective
    if p is None:
        tip = "rules belong to a perspective: open one first"
        out.append(Guidepost("edge:rule", f"Rule for {t}", tip, enabled=False))
        out.append(Guidepost("edge:hide", f"Hide {t}", tip, enabled=False))
        return out
    rules = list(p.get("rules") or [])
    mine = [k for k, r in enumerate(rules) if (r.get("match") or {}).get("edge") == t]
    if mine:
        k = mine[-1]  # the last one has the final say
        out.append(_go(f"rule:{k}", f"Rule #{k} for {t}", rule_label(k, rules[k])))
    else:
        out.append(
            Guidepost(
                "edge:rule",
                f"Rule for {t}",
                f"a rule styling every {t} edge, to tune",
                path="rules",
                value=[*rules, {"match": {"edge": t}, "style": "solid"}],
            )
        )
    hidden = bool(mine) and rules[mine[-1]].get("opacity") == HIDDEN
    out.append(
        Guidepost(
            "edge:hide",
            f"Hide {t}",
            f"every {t} edge faint" + (" (in effect)" if hidden else ""),
            enabled=not hidden,
            # its rule turns faint; with none, a rule that only does that
            path=f"rules[{mine[-1]}].opacity" if mine else "rules",
            value=HIDDEN if mine else [*rules, {"match": {"edge": t}, "opacity": HIDDEN}],
        )
    )
    return out
