"""Guideposts: the buttons a backstage window offers around the selected part (D33).

Two kinds, as plain data a window turns into buttons:

- **Ways on** (``select``): the stage before and after in the chain, the rules of the Rules
  stage, the rule a Why card names; choosing one selects that part.
- **Quick settings** (``path`` and ``value``), where a few choices say most: a rule's emphasis,
  the face a pose puts its focus on, the pace of the change steps. Choosing one is a tuning.

Each is offered only where it applies, and a setting already in effect is shown, not offered.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from graphkit_core.backstage.graph import Why, backstage_graph, rule_label
from graphkit_core.backstage.tuning import Backstage, value_at
from graphkit_core.perspective.compose import FACES

EMPHASIS_LABELS = {
    "strong": "Strong border",
    "halo": "Halo",
    "dashed": "Dashed border",
    "bold": "Bold name",
    "none": "No emphasis",
}
PACES = {"Brisk": (300, 400, 300), "Calm": (1000, 1000, 1000)}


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


def guideposts(state: Backstage, part: str, why: Why | None = None) -> list[Guidepost]:
    """The guideposts for the selected ``part`` of the backstage graph."""
    g = backstage_graph(state, why)
    if part not in g:
        return []
    out: list[Guidepost] = []
    then = {e.source: e.target for e in g.edges.values() if e.type == "THEN"}
    before = {b: a for a, b in then.items()}
    p = state.perspective or {}
    rules = p.get("rules") or []
    if part.startswith("stage:"):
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
