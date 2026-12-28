"""The view's own settings: change steps, the layered layout's gaps, the roll-out policy (D31).

They belong to the view, not to a perspective, so a backstage window (D32) can show and tune
them whatever perspective is in use. The dict form is what a tuning set saves:

    [steps]       out = 1000, move = 1000, in = 1000      # ms each
    [layout]      rank_gap = 170, node_gap = 44          # the layered layout, without a pose
                  clear_links = false                    # links run between nodes, not behind them
    [roll_out]    roll_out_scale = 1.3, keep_scale = 0.9, max_nodes = 24, fields = 5
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from graphkit_core.perspective.detail import Detail

# (section, key) -> (low, high, whole number): the ranges a tuning is held to
RANGES: Mapping[tuple[str, str], tuple[float, float, bool]] = {
    ("steps", "out"): (0, 5000, True),
    ("steps", "move"): (0, 5000, True),
    ("steps", "in"): (0, 5000, True),
    ("layout", "rank_gap"): (10, 2000, False),
    ("layout", "node_gap"): (4, 1000, False),
    ("roll_out", "roll_out_scale"): (0.1, 10, False),
    ("roll_out", "keep_scale"): (0.1, 10, False),
    ("roll_out", "max_nodes"): (0, 500, True),
    ("roll_out", "fields"): (0, 20, True),
}
SWITCHES = frozenset({("layout", "clear_links")})  # on or off: these have no range
HELP: Mapping[tuple[str, str], str] = {
    ("steps", "out"): "ms: nodes leaving fade out",
    ("steps", "move"): "ms: the nodes in both glide to their new places, the view with them",
    ("steps", "in"): "ms: new nodes fade in",
    ("layout", "rank_gap"): "between the ranks of the layered layout",
    ("layout", "node_gap"): "between nodes in a layer",
    ("layout", "clear_links"): "links run through the gaps between nodes, not behind them",
    ("roll_out", "roll_out_scale"): "names alone would fit this much larger: show cards",
    ("roll_out", "keep_scale"): "cards stay while they fit at least this large",
    ("roll_out", "max_nodes"): "more nodes than this: names only",
    ("roll_out", "fields"): "property lines on a card",
}


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class ViewSettings:
    phase_ms: tuple[int, int, int] = (1000, 1000, 1000)  # out, move, in
    rank_gap: float = 170.0
    node_gap: float = 44.0
    detail: Detail = field(default_factory=Detail)
    clear_links: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = self.detail
        out, move, in_ = self.phase_ms
        return {
            "steps": {"out": out, "move": move, "in": in_},
            "layout": {
                "rank_gap": self.rank_gap,
                "node_gap": self.node_gap,
                "clear_links": self.clear_links,
            },
            "roll_out": {
                "roll_out_scale": d.roll_out_scale,
                "keep_scale": d.keep_scale,
                "max_nodes": d.max_nodes,
                "fields": d.fields,
            },
        }


def parse_settings(data: Mapping[str, Any]) -> ViewSettings:
    """Settings from their dict form; missing values keep the defaults. Raises SettingsError
    naming the value and its range."""
    if not isinstance(data, Mapping):
        raise SettingsError("view settings: a table with steps, layout, roll_out")
    base = ViewSettings().to_dict()
    for section, values in data.items():
        if section not in base:
            raise SettingsError(f"{section}: unknown; sections: {', '.join(base)}")
        if not isinstance(values, Mapping):
            raise SettingsError(f"{section}: a table")
        for key, v in values.items():
            if (section, key) == ("layout", "layer_gap"):  # its name before D34
                key = "rank_gap"
            if (section, key) in SWITCHES:
                if not isinstance(v, bool):
                    raise SettingsError(f"{section}.{key}: true or false")
                base[section][key] = v
                continue
            if (section, key) not in RANGES:
                raise SettingsError(f"{section}.{key}: unknown; keys: {', '.join(base[section])}")
            lo, hi, whole = RANGES[section, key]
            ok = not isinstance(v, bool) and isinstance(v, int if whole else int | float)
            if not ok or not lo <= v <= hi:
                kind = "a whole number" if whole else "a number"
                raise SettingsError(f"{section}.{key}: {kind} from {lo:g} to {hi:g}")
            base[section][key] = v
    r = base["roll_out"]
    if r["keep_scale"] > r["roll_out_scale"]:
        raise SettingsError("roll_out.keep_scale: at most roll_out_scale (or the view flickers)")
    s = base["steps"]
    return ViewSettings(
        (s["out"], s["move"], s["in"]),
        float(base["layout"]["rank_gap"]),
        float(base["layout"]["node_gap"]),
        Detail(float(r["roll_out_scale"]), float(r["keep_scale"]), r["max_nodes"], r["fields"]),
        base["layout"]["clear_links"],
    )
