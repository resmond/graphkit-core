"""An MWidget's state (its state of showing, its values, the person's own layout) and the two
files that keep layouts: the person's ``Store`` and the shared ``Defaults``."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.mwidget.layout import Layout, effective

STATES = ("label", "peek", "open", "expanded")
# where a panel stands, beside its state of showing (D69; the desk's rules: ``mwidget.desk``)
PLACEMENTS = ("docked", "floating", "shrunk")
KEPT_STATES = ("label", "open")  # peek lasts while pointed at; expanded is left as open


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except ValueError:
        return {}  # a damaged file starts over: it holds only presentation state
    return data if isinstance(data, dict) else {}


@dataclass
class State:
    state: str = "label"
    values: dict[str, Any] = field(default_factory=dict)
    layout: Layout = field(default_factory=Layout)  # the in-presentation layer

    def to_json(self) -> dict[str, Any]:
        kept = (
            self.state
            if self.state in KEPT_STATES
            else "open"
            if self.state == "expanded"
            else "label"
        )
        out: dict[str, Any] = {"state": kept, "values": dict(self.values)}
        if not self.layout.is_empty():
            out["layout"] = self.layout.to_json()
        return out

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> State:
        state = data.get("state", "label")
        return cls(
            state if state in KEPT_STATES else "label",
            dict(data.get("values") or {}),
            Layout.from_json(data.get("layout")),
        )


class Store:
    """The in-presentation layer: every MWidget's state for one person, in one JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        raw = _read(self.path).get("mwidgets") or {}
        self.states: dict[str, State] = {}
        for k, v in raw.items():
            try:
                self.states[str(k)] = State.from_json(v)
            except (TypeError, ValueError, AttributeError):
                continue

    def state(self, mwidget: str) -> State:
        return self.states.setdefault(mwidget, State())

    def value(self, mwidget: str, key: str, default: Any = None) -> Any:
        return self.state(mwidget).values.get(key, default)

    def set_value(self, mwidget: str, key: str, value: Any) -> None:
        self.state(mwidget).values[key] = value

    def set_state(self, mwidget: str, state: str) -> None:
        if state not in STATES:
            raise ValueError(f"{state!r} is not one of {STATES}")
        self.state(mwidget).state = state

    def reset(self, mwidget: str) -> None:
        """Drop the person's own layout of one MWidget (values stay)."""
        self.state(mwidget).layout = Layout()

    def save(self) -> None:
        data = {k: v.to_json() for k, v in sorted(self.states.items())}
        _write(self.path, {"mwidgets": data})


class Defaults:
    """The presentation rules layer: the shared layouts, kept in a file beside the code, changed
    only by publishing someone's own layout."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        raw = _read(self.path).get("mwidgets") or {}
        self.layouts = {str(k): Layout.from_json(v) for k, v in raw.items() if isinstance(v, dict)}

    def layout(self, mwidget: str) -> Layout:
        return self.layouts.get(mwidget, Layout())

    def shown(self, mwidget: str, store: Store, asked: Layout | None = None) -> Layout:
        """The layout in effect: the person's own over these rules; ``asked``: what a script or
        an agent asked for, between the two (``asks``)."""
        under = self.layout(mwidget)
        if asked is not None:
            under = effective(under, asked)
        return effective(under, store.state(mwidget).layout)

    def publish(self, mwidget: str, store: Store, allowed: Callable[[], tuple[bool, str]]) -> None:
        """Make the person's own layout the rule for everyone, and clear it from their layer.
        ``allowed`` says whether they may publish and why (asked now, not earlier); refused, it
        raises PermissionError with that reason and changes nothing."""
        ok, why = allowed()
        if not ok:
            raise PermissionError(why)
        self.layouts[mwidget] = self.shown(mwidget, store)
        store.reset(mwidget)
        self.save()
        store.save()

    def save(self) -> None:
        data = {k: v.to_json() for k, v in sorted(self.layouts.items()) if not v.is_empty()}
        _write(self.path, {"mwidgets": data})
