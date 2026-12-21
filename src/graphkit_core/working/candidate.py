"""A candidate lens: a way of looking, kept as its rule and the revision it was worked out on,
never as a fact (requirement 3). Saved as YAML; read back, it is rebuilt from the facts of a
working graph, and says when the graph is not the one it was made on and how much of it holds.

The groups are kept beside the rule only to compare a rebuild with, and the files of each unit
so that a lens of one group (``graphkit_core.lens``, ``[grouping]``) can name its members without
working it out again: the rule is the lens.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from graphkit_core.working.compile import WorkingGraph
from graphkit_core.working.grouping import Grouping, GroupingRule, group, pair_share, units_of

FORMAT = "graphkit/candidate-lens/1"


@dataclass(frozen=True)
class CandidateLens:
    name: str
    question: str  # the question's id: which facts it is worked out from
    inputs: Mapping[str, Any]
    rule: GroupingRule
    revision: str  # of the source the facts came from
    made: str = ""  # ISO date
    groups: tuple[tuple[str, ...], ...] = ()  # the named groups when it was made
    note: str = ""
    files: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # unit -> member ids
    stability: float | None = None  # when it was made
    top: tuple[tuple[str, ...], ...] = ()  # each named group's most linked units

    def group_holding(self, unit: str) -> int:
        """The index of the named group that holds ``unit`` (a unit, or one of its files)."""
        for i, g in enumerate(self.groups):
            if unit in g or any(unit in self.files.get(u, ()) for u in g):
                return i
        raise KeyError(f"{unit!r} is in none of the {len(self.groups)} groups of {self.name}")

    def members_of(self, i: int) -> list[str]:
        """The member ids (files) of named group ``i``; a unit stands for itself when its files
        were not kept."""
        if not 0 <= i < len(self.groups):
            raise IndexError(f"{self.name} has {len(self.groups)} groups, not a number {i + 1}")
        return [f for u in self.groups[i] for f in self.files.get(u, (u,))]

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "name": self.name,
            "kind": "grouping",
            "question": self.question,
            "inputs": dict(self.inputs),
            "rule": {"name": self.rule.name, **self.rule.settings()},
            "revision": self.revision,
            "made": self.made,
            "note": self.note,
            "stability": self.stability,
            "groups": [list(g) for g in self.groups],
            "top": [list(t) for t in self.top],
            "files": {u: list(f) for u, f in self.files.items()},
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> CandidateLens:
        if d.get("format") != FORMAT:
            raise ValueError(f"not a candidate lens ({FORMAT}): {d.get('format')!r}")
        rule = dict(d["rule"])
        name = rule.pop("name")
        return cls(
            d["name"],
            d["question"],
            dict(d.get("inputs") or {}),
            GroupingRule(name, **rule),
            str(d.get("revision", "")),
            str(d.get("made", "")),
            tuple(tuple(g) for g in d.get("groups") or ()),
            str(d.get("note", "")),
            {u: tuple(f) for u, f in (d.get("files") or {}).items()},
            d.get("stability"),
            tuple(tuple(t) for t in d.get("top") or ()),
        )

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True))
        return path

    @classmethod
    def load(cls, path: Path) -> CandidateLens:
        return cls.from_dict(yaml.safe_load(Path(path).read_text()))


def candidate(
    name: str, wg: WorkingGraph, grouping: Grouping, note: str = "", made: str = ""
) -> CandidateLens:
    """Keep a grouping worked out on ``wg`` as a candidate lens."""
    named = [sorted(g) for g in grouping.named]
    kept = {u for g in named for u in g}
    files = units_of(wg.graph, wg.nodes_in("members"), grouping.rule.unit)
    index = {g: i for i, g in enumerate(grouping.groups)}
    return CandidateLens(
        name,
        wg.question.id,
        dict(wg.inputs),
        grouping.rule,
        wg.revision,
        made or date.today().isoformat(),
        tuple(tuple(g) for g in named),
        note,
        {u: tuple(sorted(f)) for u, f in files.items() if u in kept},
        grouping.stability,
        tuple(tuple(grouping.top.get(index[g], ())) for g in grouping.named),
    )


@dataclass(frozen=True)
class Rebuilt:
    lens: CandidateLens
    grouping: Grouping
    stale: bool  # the facts are of another revision than the lens was made on
    same: bool  # the same groups as when it was made
    kept: float  # of the pairs it put together then, the share it puts together now
    why: Sequence[str] = field(default_factory=tuple)

    def text(self) -> str:
        head = f"{self.lens.name} ({self.lens.rule.name}), made on {self.lens.revision}"
        state = "stale: " + "; ".join(self.why) if self.stale else "current"
        return (
            f"{head}: {state}; "
            + ("the same groups" if self.same else f"{self.kept:.0%} of its pairs kept")
            + f" ({len(self.grouping.named)} groups now)"
        )


def rebuild(lens: CandidateLens, wg: WorkingGraph, seeds: int = 1) -> Rebuilt:
    """Work the lens out again from ``wg``'s facts, and compare with what it was."""
    why = []
    if wg.question.id != lens.question:
        raise ValueError(f"the lens is worked out from {lens.question!r}, not {wg.question.id!r}")
    if dict(wg.inputs) != dict(lens.inputs):
        why.append(f"asked with {dict(wg.inputs)}, made with {dict(lens.inputs)}")
    if wg.revision != lens.revision:
        why.append(f"the graph is at {wg.revision or 'an unknown revision'}")
    g = group(wg.graph, wg.nodes_in("members"), lens.rule, seeds)
    then = [set(x) for x in lens.groups]
    now = {frozenset(x) for x in g.named}
    units = {u for x in lens.groups for u in x}
    return Rebuilt(
        lens,
        g,
        bool(why),
        now == {frozenset(x) for x in then},
        pair_share(then, [set(x) for x in now], units),
        tuple(why),
    )
