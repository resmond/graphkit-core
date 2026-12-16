"""How an MWidget's items are laid out, layer over layer, and moved between MWidgets."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from graphkit_core.mwidget.spec import Item, Spec

HOME = ""  # an `away` value that brings an item back to its own MWidget


@dataclass
class Layout:
    """One layer's layout of one MWidget. ``None`` and empty mean "not set in this layer": the layer
    below decides. ``order`` names the MWidget's own items by key and items moved in from another
    MWidget as ``<that id>/<key>``; ``away`` sends an own item to another MWidget."""

    order: list[str] | None = None
    hidden: list[str] | None = None
    labels: dict[str, str] = field(default_factory=dict)
    widths: dict[str, int] = field(default_factory=dict)
    away: dict[str, str] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return (
            self.order is None
            and self.hidden is None
            and not self.labels
            and not self.widths
            and not self.away
        )

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.order is not None:
            out["order"] = list(self.order)
        if self.hidden is not None:
            out["hidden"] = list(self.hidden)
        for name in ("labels", "widths", "away"):
            if getattr(self, name):
                out[name] = dict(getattr(self, name))
        return out

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> Layout:
        data = data or {}
        order, hidden = data.get("order"), data.get("hidden")
        return cls(
            [str(k) for k in order] if order is not None else None,
            [str(k) for k in hidden] if hidden is not None else None,
            {str(k): str(v) for k, v in (data.get("labels") or {}).items()},
            {str(k): int(v) for k, v in (data.get("widths") or {}).items()},
            {str(k): str(v) for k, v in (data.get("away") or {}).items()},
        )


def effective(rules: Layout, own: Layout) -> Layout:
    """The person's own layer over the presentation rules (both for one MWidget). The code layer
    (the spec) is applied by ``arranged``."""
    away = {**rules.away, **own.away}
    return Layout(
        own.order if own.order is not None else rules.order,
        own.hidden if own.hidden is not None else rules.hidden,
        {**rules.labels, **own.labels},
        {**rules.widths, **own.widths},
        {k: v for k, v in away.items() if v != HOME},
    )


@dataclass(frozen=True)
class Placed:
    """One item where it stands now."""

    ref: str  # its key in the MWidget it stands in: ``key``, or ``<home id>/<key>`` if moved in
    home: str  # the MWidget whose spec it comes from
    item: Item
    label: str
    width: int  # 0: as the host likes
    hidden: bool


def arranged(specs: dict[str, Spec], layouts: dict[str, Layout]) -> dict[str, list[Placed]]:
    """Every MWidget's items in order, hidden ones included (marked). ``layouts`` are effective
    layouts by MWidget id (missing: nothing set). Items the spec no longer has are dropped; items it
    has gained go at the end; an item sent to an MWidget that does not exist, or cannot hold
    it (a part sent to a menu bar), stays home."""
    lay = {sid: layouts.get(sid) or Layout() for sid in specs}
    refs: dict[str, list[str]] = {sid: [] for sid in specs}
    placed: dict[str, dict[str, Placed]] = {sid: {} for sid in specs}
    moves = [
        (
            sid,
            item,
            t
            if (t := lay[sid].away.get(item.key, sid)) in specs and specs[t].accepts(item)
            else sid,
        )
        for sid, spec in specs.items()
        for item in spec.items
    ]
    moves.sort(key=lambda m: m[0] != m[2])  # an MWidget's own items first, those moved in after
    for sid, item, target in moves:
        ref = item.key if target == sid else f"{sid}/{item.key}"
        refs[target].append(ref)
        t = lay[target]
        own_label = lay[sid].labels.get(item.key)
        label = t.labels.get(ref, own_label if own_label is not None else item.label)
        if t.hidden is not None:
            hidden = ref in t.hidden
        else:  # the code layer hides it at home; moved somewhere, it was moved to be seen
            hidden = item.hidden and target == sid
        placed[target][ref] = Placed(ref, sid, item, label, t.widths.get(ref, 0), hidden)
    out: dict[str, list[Placed]] = {}
    for sid in specs:
        order = lay[sid].order
        have = refs[sid]
        if order is None:
            keys = have
        else:
            keys = [r for r in order if r in placed[sid]] + [r for r in have if r not in order]
        out[sid] = [placed[sid][r] for r in keys]
    return out


def move_item(layout: Layout, refs: list[str], ref: str, by: int) -> None:
    """Move ``ref`` up (negative) or down by ``by`` places in ``layout`` (the person's own layer);
    ``refs`` is the order shown now, which the layer takes over if it had none."""
    order = list(layout.order) if layout.order is not None else list(refs)
    order = [r for r in order if r in refs] + [r for r in refs if r not in order]
    i = order.index(ref)
    j = max(0, min(len(order) - 1, i + by))
    order.insert(j, order.pop(i))
    layout.order = order
