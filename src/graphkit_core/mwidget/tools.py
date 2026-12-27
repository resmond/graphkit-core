"""The desk's tools for agents (group ``layout``; D69): read where every panel stands, and change it
with the same ops a person's hands make (``mwidget.desk``). A guide uses them to bring panels into
view for an explanation: zoom out to show the whole, focus two panels, fit one, then put it back.
None saves a file or runs code; every op shows at once in the person's window.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from graphkit_core.components.words import AGENT
from graphkit_core.mwidget.desk import OPS, Desk, Refused, state
from graphkit_core.tools import ToolSpec, grouped

GROUP = "layout"


def layout_tools(
    desk: Callable[[], Desk],
    apply: Callable[[dict[str, Any]], None],
    hovered: Callable[[], str] = lambda: "",
    by: Callable[[], str] = lambda: AGENT,
) -> list[ToolSpec]:
    """``desk`` gives the window's desk; ``apply`` does one op in the window (so the window draws
    it); ``hovered`` names the panel under the pointer (the attention rule spares it). ``by``:
    who the ops are by (D88): an agent, unless the host knows a script is calling. Whoever calls
    cannot say otherwise: an op's own ``by`` is replaced."""

    def read() -> dict[str, Any]:
        return state(desk(), hovered())

    def op(ops: list[dict[str, Any]]) -> dict[str, Any]:
        done, refused = 0, []
        for one in ops:
            try:
                apply({**one, "by": by()})
                done += 1
            except Refused as why:  # the person's own stands, and the rest is still done
                refused.append({"op": one, "why": str(why)})
        said = {"refused": refused} if refused else {}
        return {"done": done, **said, **state(desk(), hovered())}

    return grouped(
        GROUP,
        [
            ToolSpec(
                "layout_state",
                "Where every panel of the window stands: id, title, shown, placement (docked, "
                "floating, shrunk), area, attention (low, medium, high), rect (fractions of the "
                "desk), its sections (id, title, open or folded); the desk view (zoom, pan), the "
                "look (density, motion), the theme (scheme, tone) and the ops there are.",
                read,
                effect="read",
            ),
            ToolSpec(
                "layout_op",
                "Change the window's layout with ops, in order, each a dict with 'op' and its "
                "arguments, e.g. {op: 'show', surface: 'lenses'}, {op: 'float', surface: "
                "'console'}, {op: 'dock', surface, area: 'left' | 'right' | 'bottom', before: "
                "another docked there} (area and before may be left out), {op: 'shrink', surface: "
                "'chat'}, {op: 'move', surface, x, y}, "
                "{op: 'size', surface, w, h} (desk fractions), {op: 'fold', section}, "
                "{op: 'tear', section}, {op: 'put', section, surface, beside: true}, "
                "{op: 'home', section}, {op: 'guide_focus', surfaces: [...], active: [...]} "
                "(focus high, active medium, the rest low), {op: 'guide_clear'}, {op: 'zoom', "
                "value: 0.5}, {op: 'fit', surfaces: [...]}, {op: 'view'} (back to 100%), "
                "{op: 'text', scale: 1.2} (all text around the graph), {op: 'font', surface, "
                "scale} (one panel's), {op: 'standard'}. Ops: " + ", ".join(OPS) + ". "
                "The person sees each change. What the person set themselves is not changed: such "
                "an op is listed under 'refused', and the person is offered to allow it; do not "
                "send it again.",
                op,
                {
                    "type": "object",
                    "properties": {
                        "ops": {
                            "type": "array",
                            "items": {"type": "object", "properties": {"op": {"type": "string"}}},
                            "minItems": 1,
                        }
                    },
                    "required": ["ops"],
                },
                effect="view",
            ),
        ],
    )
