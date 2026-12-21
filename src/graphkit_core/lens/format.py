"""Lenses (no Qt): named, saved selections of nodes (decision D26), and how they combine.

A lens file is TOML, one lens per file, kept in the work items folder's ``lenses/``::

    name = "DAG mutators"
    description = "Functions that directly change the dependency graph, reviewed"
    tags = ["dependency-graph"]

    [results]                       # members from a results collection (a model job's run)
    run = "2026-12-06-dag-mutation" # a run directory's name in the source's results folders,
                                    #   or a path
    where = { directness = "direct", mutates = { in = ["objects", "links"] } }
    review = "accepted"             # accepted | not-rejected | any; left out: accepted once
                                    #   the run has verdicts, else any

or, instead of ``[results]``::

    [query]                         # members from a named query of the open source
    name = "callers"
    args = { name = "App::DocumentObject::touch" }

or one group of a candidate lens worked out by the working-graph engine (decision D71)::

    [grouping]
    candidate = "partdesign-by-links.yaml"  # a candidate lens file (graphkit/candidate-lens/1),
                                            #   beside this file or a path
    holding = "src/Mod/PartDesign/App/FeaturePad"  # the group that holds this unit or file,
    # group = 3                     #   or its number, 1 being the largest
    key = "freecad:{id}"            # the source's uid for a member id (default "{id}")

Members are node uids (keys the source knows). Lenses combine by intersection (``all``) or
union (``any``). Every error names where it is, so a model that wrote the file can correct it.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from graphkit_core.lens.results import REVIEW_FILTERS, Results, ResultsError, check_where

if TYPE_CHECKING:
    from graphkit_core.working.candidate import CandidateLens

TOP = ("name", "description", "tags", "results", "query", "grouping")
KINDS = ("results", "query", "grouping")
COMBINE = ("all", "any")


class LensError(ValueError):
    """A lens file that cannot be used, with where and what is wrong."""


@dataclass(frozen=True)
class Lens:
    name: str
    description: str = ""
    tags: tuple[str, ...] = ()
    run: str | None = None  # [results] run
    where: Mapping[str, Any] = field(default_factory=dict)  # [results] where
    review: str | None = None  # [results] review
    query: str | None = None  # [query] name
    args: Mapping[str, Any] = field(default_factory=dict)  # [query] args
    candidate: str | None = None  # [grouping] candidate
    holding: str | None = None  # [grouping] holding
    group: int | None = None  # [grouping] group (1 = the largest)
    key: str = "{id}"  # [grouping] key
    folder: Path | None = field(default=None, compare=False)  # where the file was read from

    @property
    def kind(self) -> str:
        if self.run is not None:
            return "results"
        return "grouping" if self.candidate is not None else "query"

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "kind": self.kind}
        if self.description:
            out["description"] = self.description
        if self.tags:
            out["tags"] = list(self.tags)
        if self.run is not None:
            out["run"] = self.run
            if self.where:
                out["where"] = dict(self.where)
            if self.review:
                out["review"] = self.review
        elif self.candidate is not None:
            out["candidate"] = self.candidate
            if self.holding is not None:
                out["holding"] = self.holding
            if self.group is not None:
                out["group"] = self.group
            if self.key != "{id}":
                out["key"] = self.key
        else:
            out["query"] = self.query
            if self.args:
                out["args"] = dict(self.args)
        return out


def parse(data: Mapping[str, Any]) -> Lens:
    if unknown := sorted(set(data) - set(TOP)):
        raise LensError(f"unknown keys {unknown} (allowed: {', '.join(TOP)})")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise LensError("name: a non-empty string")
    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise LensError("tags: a list of strings")
    if sum(k in data for k in KINDS) != 1:
        raise LensError(
            "give one of [results] (a run's records), [query] (a named query) or [grouping] "
            "(one group of a candidate lens)"
        )
    base = Lens(name.strip(), str(data.get("description", "")), tuple(tags))
    if "grouping" in data:
        return _grouping(base, data["grouping"])
    if "results" in data:
        r = data["results"]
        if not isinstance(r, Mapping) or not set(r) <= {"run", "where", "review"}:
            raise LensError("results: a table with run, where and review")
        if not isinstance(r.get("run"), str) or not r["run"].strip():
            raise LensError("results.run: a run directory's name or path")
        where = r.get("where", {})
        try:
            check_where(where, "results.where")
        except ResultsError as exc:
            raise LensError(str(exc)) from None
        review = r.get("review")
        if review is not None and review not in REVIEW_FILTERS:
            raise LensError(f"results.review: one of {', '.join(REVIEW_FILTERS)}")
        return Lens(base.name, base.description, base.tags, r["run"].strip(), where, review)
    q = data["query"]
    if not isinstance(q, Mapping) or not set(q) <= {"name", "args"}:
        raise LensError("query: a table with name and args")
    if not isinstance(q.get("name"), str) or not q["name"]:
        raise LensError("query.name: a named query of the source")
    args = q.get("args", {})
    if not isinstance(args, Mapping):
        raise LensError("query.args: a table of the query's parameters")
    return Lens(base.name, base.description, base.tags, query=q["name"], args=dict(args))


def _grouping(base: Lens, g: Any) -> Lens:
    if not isinstance(g, Mapping) or not set(g) <= {"candidate", "holding", "group", "key"}:
        raise LensError("grouping: a table with candidate, holding or group, and key")
    if not isinstance(g.get("candidate"), str) or not g["candidate"].strip():
        raise LensError("grouping.candidate: a candidate lens file's name or path")
    if ("holding" in g) == ("group" in g):
        raise LensError("grouping: give holding (a unit or file in it) or group (its number)")
    holding = g.get("holding")
    if holding is not None and (not isinstance(holding, str) or not holding):
        raise LensError("grouping.holding: a unit or a file")
    number = g.get("group")
    bad = isinstance(number, bool) or not isinstance(number, int) or number < 1
    if number is not None and bad:
        raise LensError("grouping.group: a number from 1 (the largest group)")
    key = g.get("key", "{id}")
    if not isinstance(key, str) or "{id}" not in key:
        raise LensError('grouping.key: a string with {id} in it, e.g. "freecad:{id}"')
    return Lens(
        base.name,
        base.description,
        base.tags,
        candidate=g["candidate"].strip(),
        holding=holding,
        group=number,
        key=key,
    )


def loads(text: str) -> Lens:
    try:
        return parse(tomllib.loads(text))
    except tomllib.TOMLDecodeError as exc:
        raise LensError(f"not TOML ({exc})") from None


def load(path: str | Path) -> Lens:
    try:
        lens = loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise LensError(f"{path}: {exc.strerror or exc}") from None
    return replace(lens, folder=Path(path).parent)


@dataclass(frozen=True)
class Membership:
    """A lens's members, and what was used to find them."""

    lens: str
    uids: tuple[str, ...]
    results: Results | None = None  # for a results lens: the collection, with its reviews
    review: str | None = None  # the review filter applied
    grouping: CandidateLens | None = None  # for a grouping lens: the candidate lens
    group: int | None = None  # and the index of its group there

    def about(self) -> str:
        """For a grouping lens, what it is in a few plain lines (empty for the others)."""
        if self.grouping is None or self.group is None:
            return ""
        c, i = self.grouping, self.group
        g = c.groups[i]
        top = ", ".join(t.rsplit("/", 1)[-1] for t in (c.top[i] if i < len(c.top) else ())[:3])
        firm = (
            "" if c.stability is None else f", and {c.stability:.0%} of its pairs hold across seeds"
        )
        return (
            f"Group {i + 1} of {len(c.groups)} in the candidate lens {c.name!r} "
            f"({c.rule.name}): {len(g)} units, {len(self.uids)} files"
            + (f", most linked {top}" if top else "")
            + f". Worked out from facts at {c.revision or 'an unknown revision'}{firm}; "
            "a way of looking, not a fact."
        )


def candidate_for(lens: Lens) -> CandidateLens:
    """The candidate lens a grouping lens names, beside its file or by path."""
    from graphkit_core.working.candidate import CandidateLens

    path = Path(lens.candidate or "").expanduser()
    if not path.is_absolute() and lens.folder is not None:
        path = lens.folder / path
    try:
        return CandidateLens.load(path)
    except OSError as exc:
        raise LensError(f"{lens.name}: candidate {path}: {exc.strerror or exc}") from None
    except (ValueError, KeyError, TypeError) as exc:
        raise LensError(f"{lens.name}: candidate {path}: {exc}") from None


def members(
    lens: Lens,
    results_for: Callable[[str], Results] | None = None,
    run_query: Callable[[str, Mapping[str, Any]], Iterable[str]] | None = None,
    grouping_for: Callable[[Lens], CandidateLens] = candidate_for,
) -> Membership:
    """The lens's member uids: from its results collection (``results_for`` finds a run by
    name), from the source's named query (``run_query`` returns the uids it shows), or from one
    group of a candidate lens (``grouping_for`` reads it; the group as it was saved)."""
    if lens.candidate is not None:
        c = grouping_for(lens)
        try:
            i = c.group_holding(lens.holding) if lens.holding is not None else (lens.group or 1) - 1
            ids = c.members_of(i)
        except (KeyError, IndexError) as exc:
            raise LensError(f"{lens.name}: {exc.args[0]}") from None
        uids = tuple(dict.fromkeys(lens.key.replace("{id}", m) for m in ids))
        return Membership(lens.name, uids, grouping=c, group=i)
    if lens.run is not None:
        if results_for is None:
            raise LensError(f"{lens.name}: no results collections here")
        res = results_for(lens.run)
        review = lens.review or ("accepted" if res.reviews else "any")
        return Membership(lens.name, tuple(res.select(lens.where, review)), res, review)
    if run_query is None:
        raise LensError(f"{lens.name}: no source open to run query {lens.query!r}")
    return Membership(lens.name, tuple(dict.fromkeys(run_query(lens.query or "", lens.args))))


def combine(sets: Iterable[Iterable[str]], how: str = "all") -> list[str]:
    """Lenses together: ``all`` keeps the uids in every set (intersection), ``any`` those in
    some (union); in the order first seen."""
    if how not in COMBINE:
        raise LensError(f"combine: one of {', '.join(COMBINE)}")
    lists = [list(dict.fromkeys(s)) for s in sets]
    if not lists:
        return []
    if how == "any":
        return list(dict.fromkeys(u for lst in lists for u in lst))
    rest = [set(lst) for lst in lists[1:]]
    return [u for u in lists[0] if all(u in s for s in rest)]


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not s:
        raise LensError("name: needs letters or digits")
    return s


class LensStore:
    """Saved lenses: one TOML file per lens in a folder (the work items folder's ``lenses/``),
    named by its slug; ``also`` are folders read too (shared lenses), never written."""

    def __init__(self, root: str | Path, also: Iterable[str | Path] = ()) -> None:
        self.root = Path(root)
        self.also = [Path(p).expanduser() for p in also]

    def files(self) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for folder in [self.root, *self.also]:
            if folder.is_dir():
                for p in sorted(folder.glob("*.toml")):
                    out.setdefault(p.stem, p)  # the work items' own lens wins over a shared one
        return out

    def names(self) -> list[str]:
        return sorted(self.files())

    def entries(self) -> list[dict[str, Any]]:
        out = []
        for stem, path in sorted(self.files().items()):
            try:
                out.append({"file": stem, **load(path).describe()})
            except LensError as exc:
                out.append({"file": stem, "error": str(exc)})
        return out

    def load(self, name: str) -> Lens:
        files = self.files()
        path = files.get(name) or files.get(slug(name))
        if path is None:
            raise LensError(f"no lens {name!r}; saved: {sorted(files)}")
        try:
            return load(path)
        except LensError as exc:
            raise LensError(f"{path.name}: {exc}") from None

    def save(self, text: str, overwrite: bool = False) -> Path:
        """Write a lens file (checked first) as ``<slug of its name>.toml``."""
        lens = loads(text)
        path = self.root / f"{slug(lens.name)}.toml"
        if path.exists() and not overwrite:
            raise LensError(f"{path.name} exists; save with overwrite to replace it")
        self.root.mkdir(parents=True, exist_ok=True)
        path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        return path
