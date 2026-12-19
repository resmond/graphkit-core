"""The arrangement tools: a model sees and changes the arrangement the person sees (D70).

- ``describe_arrangement``: what is shown, what may be (``stack`` only when switched on and a
  painter is present, else why not), the layers and the last changes with who made them.
- ``set_arrangement``: flat, meld or stack, with layers and a meld's style. The host shows it at
  once; the change is logged as the model's, like the person's own.
- ``choose_element``: a node's own lines through every layer stay lit.

A host passes an ``ArrangementHost``: the window that shows the arrangement.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from graphkit_core.arrangement.arrange import ARRANGEMENTS, MODEL, Arranger, Asked
from graphkit_core.arrangement.places import STYLES
from graphkit_core.tools import ToolSpec, grouped

ARRANGEMENT_PROMPT = """\
A layered graph can be shown in arrangements: flat (one layer in the graph view), meld (two \
layers in one flat view, stacked keeps their order, woven puts each upper element above what it \
is derived from) and stack (every layer on a plane of its own, with lines between planes). All \
share one set of places, so switching keeps the person's bearings. Call describe_arrangement \
first: stack may be switched off or missing, and then a flat view is shown instead, with the \
reason. Change it with set_arrangement; choose_element lights one element's own lines."""


class ArrangementHost(Protocol):
    """What the tools need of the window showing an arrangement."""

    @property
    def arranger(self) -> Arranger: ...

    def arrange(
        self, kind: str, layers: Iterable[str] = (), style: str | None = None, by: str = ""
    ) -> Asked: ...

    def choose(self, element: str | None) -> None: ...


def _obj(props: dict, required: Iterable[str] = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(required)}


def arrangement_tools(host: ArrangementHost) -> list[ToolSpec]:
    def describe_arrangement() -> dict[str, Any]:
        return host.arranger.describe()

    def set_arrangement(
        arrangement: str, layers: list[str] | None = None, style: str | None = None
    ) -> dict[str, Any]:
        asked = host.arrange(arrangement, layers or (), style, by=MODEL)
        out = host.arranger.describe()["shown"]
        if asked.reason:
            out["reason"] = asked.reason
        return out

    def choose_element(element: str | None = None) -> dict[str, Any]:
        host.choose(element)
        d = host.arranger.describe()
        return {"chosen": d["chosen"], "own_lines": d["own_lines"]}

    return grouped(
        "arrangement",
        [
            ToolSpec(
                "describe_arrangement",
                "The arrangement shown (flat, meld or stack), its layers, what may be shown "
                "(stack only when switched on and a painter is present, else why not), and the "
                "last changes with who made them.",
                describe_arrangement,
                effect="read",
            ),
            ToolSpec(
                "set_arrangement",
                "Show the layered graph flat (one layer), as a meld of two layers (style "
                "stacked or woven) or as a stack of planes. Layers by name; none: the usual "
                "ones. A stack that is not available is shown flat, with the reason.",
                set_arrangement,
                _obj(
                    {
                        "arrangement": {"type": "string", "enum": list(ARRANGEMENTS)},
                        "layers": {"type": "array", "items": {"type": "string"}},
                        "style": {"type": "string", "enum": list(STYLES)},
                    },
                    ["arrangement"],
                ),
                effect="view",
            ),
            ToolSpec(
                "choose_element",
                "Light one element's own lines through every layer (no element: none).",
                choose_element,
                _obj({"element": {"type": "string"}}),
                effect="view",
            ),
        ],
    )
