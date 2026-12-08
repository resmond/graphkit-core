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

Members are node uids (keys the source knows). Lenses combine by intersection (``all``) or
union (``any``). Every error names where it is, so a model that wrote the file can correct it.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.lens.results import REVIEW_FILTERS, Results, ResultsError, check_where

TOP = ("name", "description", "tags", "results", "query")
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

    @property
    def kind(self) -> str:
        return "results" if self.run is not None else "query"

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
    if ("results" in data) == ("query" in data):
        raise LensError("give [results] (a run's records) or [query] (a named query), one of them")
    base = Lens(name.strip(), str(data.get("description", "")), tuple(tags))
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


def loads(text: str) -> Lens:
    try:
        return parse(tomllib.loads(text))
    except tomllib.TOMLDecodeError as exc:
        raise LensError(f"not TOML ({exc})") from None


def load(path: str | Path) -> Lens:
    try:
        return loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise LensError(f"{path}: {exc.strerror or exc}") from None


@dataclass(frozen=True)
class Membership:
    """A lens's members, and what was used to find them."""

    lens: str
    uids: tuple[str, ...]
    results: Results | None = None  # for a results lens: the collection, with its reviews
    review: str | None = None  # the review filter applied


def members(
    lens: Lens,
    results_for: Callable[[str], Results] | None = None,
    run_query: Callable[[str, Mapping[str, Any]], Iterable[str]] | None = None,
) -> Membership:
    """The lens's member uids: from its results collection (``results_for`` finds a run by
    name) or from the source's named query (``run_query`` returns the uids it shows)."""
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
