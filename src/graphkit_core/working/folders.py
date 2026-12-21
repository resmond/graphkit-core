"""The answer to "does a module hang together the way its folders say?", from a working graph
whose steps give the module's members (part ``members``, each with its folder and unit) and the
links between them (part ``links``; shared commits under ``history``).

Groupings are derived here (``grouping``): by links, as ``cg-structure`` does, and by shared
commits. The answer compares them with the folders and with each other, says how soft each is,
checks the grouping by links against the one the source already holds (the members' ``cluster``,
when there is one), and lists what the steps cannot see. Every item names its nodes and edges, so
``answer.why`` explains it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

from graphkit_core.working.answer import Item
from graphkit_core.working.compile import WorkingGraph
from graphkit_core.working.grouping import (
    BY_CHANGE,
    BY_LINKS,
    Grouping,
    GroupingRule,
    derive_groups,
    group,
    pair_share,
)

SOFT = 0.7  # below this share of pairs kept across seeds, the groups are not parts of it


@dataclass(frozen=True)
class FolderReading:
    folder: str = "folder"  # the members' property naming their folder
    unit: str = "unit"
    held: str = "cluster"  # the members' property with the source's own grouping, if any
    rules: tuple[GroupingRule, ...] = (BY_LINKS, BY_CHANGE)


@dataclass(frozen=True)
class FoldersAnswer:
    question: str
    inputs: Mapping[str, object]
    revision: str
    groupings: tuple[Item, ...]  # each grouping: its groups, how soft, against the source's
    agreement: tuple[Item, ...]  # the share of pairs one puts together and another does too
    within: tuple[Item, ...]  # groups that keep to one folder: where they agree
    across: tuple[Item, ...]  # groups that take in several folders
    split: tuple[Item, ...]  # folders whose units fall into several groups
    not_seen: tuple[Item, ...]

    def to_dict(self) -> dict:
        return asdict(self)

    def text(self) -> str:
        subject = ", ".join(f"{k} {v}" for k, v in self.inputs.items())
        out = [f"{self.question} ({subject}; read at {self.revision or 'an unknown revision'})"]
        for title, part in (
            ("Groupings", self.groupings),
            ("Agreement", self.agreement),
            ("Groups that keep to one folder", self.within),
            ("Groups that take in several folders", self.across),
            ("Folders split between groups", self.split),
            ("Not seen", self.not_seen),
        ):
            out += ["", title] + [f"  {i.text}" for i in part]
        return "\n".join(out)


def _short(unit: str) -> str:
    return unit.rsplit("/", 1)[-1]


def _folder_names(folders: Sequence[str]) -> dict[str, str]:
    """Folders named by what tells them apart: the part after their common prefix."""
    if not folders:
        return {}
    parts = [f.split("/") for f in folders]
    common = 0
    while all(len(p) > common + 1 for p in parts) and len({p[common] for p in parts}) == 1:
        common += 1
    return {f: "/".join(p[common:]) or f for f, p in zip(folders, parts, strict=True)}


def folders_answer(wg: WorkingGraph, reading: FolderReading = FolderReading()) -> FoldersAnswer:
    r = reading
    members = [n for n in wg.nodes_in("members") if n.properties.get(r.unit)]
    unit_folder: dict[str, str] = {}
    unit_members: dict[str, list[str]] = defaultdict(list)
    held: dict[str, set[str]] = defaultdict(set)
    for n in members:
        u = str(n.properties[r.unit])
        unit_folder.setdefault(u, str(n.properties.get(r.folder, "")))
        unit_members[u].append(n.id)
        if n.properties.get(r.held):
            held[str(n.properties[r.held])].add(u)
    units = set(unit_folder)
    name = _folder_names(sorted(set(unit_folder.values())))
    by_folder: dict[str, set[str]] = defaultdict(set)
    for u, f in unit_folder.items():
        by_folder[f].add(u)

    groupings: dict[str, Grouping] = {}
    items: list[Item] = []
    for rule in r.rules:
        g = group(wg.graph, members, rule)
        groupings[rule.name] = g
        edges = derive_groups(wg.graph, members, g)
        sizes = ", ".join(str(len(x)) for x in g.named)
        soft = g.stability is not None and g.stability < SOFT
        text = (
            f"{rule.name}: {len(g.named)} groups of {rule.min_size} units or more ({sizes}); "
            f"another seed keeps {g.stability:.0%} of the pairs"
            + (" - soft: the groups are not firm parts of the module" if soft else "")
        )
        items.append(
            Item(
                text,
                tuple(sorted({e.target for e in edges})),
                {"rule": rule.name, "groups": len(g.named), "stability": g.stability},
            )
        )
    links = groupings.get(BY_LINKS.name)
    if links is not None and held:
        same = {frozenset(x) for x in links.named} == {frozenset(x) for x in held.values()}
        items.append(
            Item(
                f"{BY_LINKS.name} against the source's own grouping ({r.held}): "
                + ("the same groups" if same else "different groups")
                + f" ({len(held)} there, {len(links.named)} here)",
                tuple(f"group:{BY_LINKS.name}:{i + 1}" for i in range(len(links.named))),
                {"same": same},
            )
        )

    # ---- agreement: folders, and each grouping, pair by pair --------------------------
    partitions: dict[str, list[set[str]]] = {"folders": list(by_folder.values())}
    partitions |= {k: [set(x) for x in g.named] for k, g in groupings.items()}
    group_ids = {
        k: tuple(f"group:{g.rule.name}:{i + 1}" for i in range(len(g.named)))
        for k, g in groupings.items()
    }
    agreement = []
    keys = list(partitions)
    for a in keys:
        for b in keys:
            if a == b:
                continue
            share = pair_share(partitions[a], partitions[b], units)
            agreement.append(
                Item(
                    f"Of the pairs {a} put together, {b} put {share:.0%} together too",
                    group_ids.get(a, ()) + group_ids.get(b, ()),
                    {"from": a, "to": b, "share": round(share, 3)},
                )
            )

    # ---- where the grouping by links and the folders part ways -------------------------
    within, across, split = [], [], []
    main = links or next(iter(groupings.values()), None)
    if main is not None:
        rule = main.rule
        for i, g in enumerate(main.named):
            where = Counter(name[unit_folder[u]] for u in g)
            gid = f"group:{rule.name}:{i + 1}"
            top = ", ".join(_short(u) for u in main.top.get(i, ())[:3])
            if len(where) == 1:
                (f,) = where
                within.append(
                    Item(
                        f"{rule.name} {i + 1} ({top}): all {len(g)} in {f}",
                        (gid,),
                        {"group": i + 1},
                    )
                )
            if len(where) > 1:
                spread = ", ".join(f"{f} {n}" for f, n in where.most_common())
                across.append(
                    Item(
                        f"{rule.name} {i + 1} ({top}): {spread}",
                        (gid,),
                        {"group": i + 1, "folders": dict(where)},
                    )
                )
        of = main.group_of()
        for f in sorted(by_folder):
            gs = Counter(of[u] + 1 for u in by_folder[f] if u in of)
            none = sum(1 for u in by_folder[f] if u not in of)
            if len(gs) > 1:
                parts = ", ".join(f"{rule.name} {g}: {n}" for g, n in sorted(gs.items()))
                split.append(
                    Item(
                        f"{name[f]} ({len(by_folder[f])} units): {parts}"
                        + (f"; {none} in no group" if none else ""),
                        tuple(f"group:{rule.name}:{g}" for g in sorted(gs)),
                        {"folder": f, "groups": dict(gs), "ungrouped": none},
                    )
                )

    # ---- not seen ------------------------------------------------------------------------
    unseen: list[Item] = []
    left = [n for n in wg.nodes_in("members") if not n.properties.get(r.unit)]
    if left:
        unseen.append(
            Item(
                f"{len(left)} of the module's files have no unit, so no grouping takes them in "
                "(files with no code in them).",
                tuple(n.id for n in left[:20]),
                {"files": len(left)},
            )
        )
    limits: dict[str, list[str]] = {}
    for step in wg.question.steps:
        for limit in step.limits:
            limits.setdefault(limit, []).append(step.id)
    for limit, sids in limits.items():
        where = f"step{'s' if len(sids) > 1 else ''} {', '.join(sids)}"
        unseen.append(Item(f"{limit} ({where})", tuple(sids), {"steps": sids}))
    unseen.append(
        Item(
            "A grouping is a way of looking: its rule and settings decide it, and Louvain "
            "decides differently with another seed.",
            (),
            {r_.name: r_.settings() for r_ in r.rules},
        )
    )
    return FoldersAnswer(
        wg.question.ask,
        dict(wg.inputs),
        wg.revision,
        tuple(items),
        tuple(agreement),
        tuple(within),
        tuple(across),
        tuple(split),
        tuple(unseen),
    )
