"""Work items as files (no Qt): a charter that rarely changes, and iterations that re-envision
where things stand.

A work item is a directory under the work items directory (usually ``.work-items/`` at a
repository root). Every file is written once and never changed, so the directory follows
ordinary git practice: the user commits, branches, merges and pushes; the app reads and writes
files only::

    .work-items/
      2026-12-02-pad-callers-sweep-7f3a/
        charter-v1-0c4e.md         # title, intent, background, related work and credit
        iterations/
          v1-5d20.md               # where things stand: plan, open questions, notes
          v2-a91b.md

The charter is the part that does not evolve with each round of work; it gets a new version
only when the intent itself changes. Each iteration is a whole picture of the evolving part (not
a diff from the last one) and names the charter it was written against. The random suffix in
each name keeps files from colliding when people work on separate branches: two "v3" files after
a merge are both kept, each naming the version it was ``based_on``.

A file reads from the top: the title with what it is and when on one line, then the body (for
an iteration, the current plan first), and at the bottom the record: a table for people and the
same fields as YAML in a comment, which is what the app reads. The heading and the table are
made from the record on writing; only the text between the body marks is the body::

    # Sweep the callers of Pad <sub>iteration 2 · 2026-12-03 · in progress</sub>

    <!-- body -->
    ## Current plan
    ...
    <!-- /body -->

    ---

    | Record | |
    |---|---|
    | Work item | `2026-12-02-pad-callers-sweep-7f3a` |
    ...
    <!-- record
    id: 2026-12-02-pad-callers-sweep-7f3a
    kind: iteration                # or charter
    version: 2
    based_on: v1-5d20
    charter: charter-v1-0c4e       # iterations: the charter it was written against
    status: in progress            # iterations: open, in progress, paused, done, dropped
    author: Ada
    created: 2026-12-03T10:00:00-06:00
    links: []                      # iterations: {kind: LINK_KINDS, ref, note}
    made_with: {backend: Claude (claude-opus-5-5)}   # when a chat drafted it
    -->

A charter's record has ``title``, ``relates_to`` (other work item ids) and ``anchors`` ({node,
source, revision}) instead of ``charter``, ``status`` and ``links``. The fields follow the
programme briefs' conventions (``id``, ``kind``, ``status``, ``relates_to``).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from graphkit_core.versioned import (
    VERSION,
    now,
    slug,
    unique_id,
    version_re,
    write_exclusive,
    write_new,
)

CHARTER = "charter"
ITERATION = "iteration"
ITERATIONS_DIR = "iterations"
STATUSES = ("open", "in progress", "paused", "done", "dropped")
PAUSED = "paused"
# What an iteration's links name. ``revision``: a point in a repository, ``<repository>@<branch,
# commit or tag>`` (e.g. ``~/src/FreeCAD-x@paused/x``); a paused iteration names its resume point
# with one.
LINK_KINDS = ("job", "script", "query", "file", "work-item", "revision")
DIR_NAME = ".work-items"
EXPORT_MARK = "<!-- work-item file: {} -->"
_EXPORT_RE = re.compile(r"^<!-- work-item file: ((?:iterations/)?[^ /\\]+\.md) -->$", re.M)
_ITERATION_RE = version_re("md")
_CHARTER_RE = re.compile(r"^charter-" + VERSION + r"\.md$")
_OLD_VERSION_RE = _ITERATION_RE  # the layout before charters: v<n>-<hex>.md at the root
_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+-[0-9a-f]{4}$")
_FIELDS = {CHARTER: ("relates_to", "anchors"), ITERATION: ("links",)}
BODY_START = "<!-- body -->"
BODY_END = "<!-- /body -->"
RECORD_START = "<!-- record"
_RECORD_RE = re.compile(r"<!-- record\n(.*?)-->\s*\Z", re.S)

TEMPLATE = """\
## Intent
{intent}

## Background

## Related work, and credit
"""

ITERATION_TEMPLATE = """\
## Current plan

## Open questions

## Since the last iteration

## Notes
"""


class WorkItemError(ValueError):
    pass


@dataclass(frozen=True)
class Version:
    """One file of a work item: a charter version or an iteration."""

    item_id: str
    name: str  # relative to the work item: charter-v<n>-<hex>.md or iterations/v<n>-<hex>.md
    meta: dict[str, Any]
    body: str
    path: Path
    item_title: str = ""  # the work item's title (from its charter), for iterations

    @property
    def kind(self) -> str:
        return str(self.meta.get("kind"))

    @property
    def is_charter(self) -> bool:
        return self.kind == CHARTER

    @property
    def ref(self) -> str:
        """How other files name it: ``charter-v1-0c4e`` or ``v2-a91b``."""
        return self.path.stem

    @property
    def number(self) -> int:
        return int(self.meta["version"])

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.item_title)

    @property
    def status(self) -> str:
        return str(self.meta.get("status", "open"))

    @property
    def label(self) -> str:
        """For lists: "Iteration v2 (a91b) 2026-12-02 Ada"."""
        suffix = self.ref.rsplit("-", 1)[1]
        what = "Charter" if self.is_charter else "Iteration"
        when = str(self.meta.get("created", ""))[:10]
        who = self.meta.get("author", "")
        return " ".join(p for p in (f"{what} v{self.number} ({suffix})", when, str(who)) if p)

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")


@dataclass
class WorkItem:
    id: str
    path: Path
    charters: list[Version] = field(default_factory=list)  # oldest first
    iterations: list[Version] = field(default_factory=list)  # oldest first, maybe none

    @property
    def charter(self) -> Version:
        return self.charters[-1]

    @property
    def iteration(self) -> Version | None:
        return self.iterations[-1] if self.iterations else None

    @property
    def files(self) -> list[Version]:
        """The charter versions, then the iterations."""
        return [*self.charters, *self.iterations]

    @property
    def title(self) -> str:
        return self.charter.title

    @property
    def status(self) -> str:
        return self.iteration.status if self.iteration else "open"

    @property
    def updated(self) -> str:
        return max(str(v.meta.get("created", "")) for v in self.files)


def parse(text: str, where: str = "") -> tuple[dict[str, Any], str]:
    """The record (the YAML in the closing comment) and the body (between the body marks) of a
    work item file; the heading line and the record table are made from the record."""
    m = _RECORD_RE.search(text)
    if not m:
        if text.startswith("---\n"):
            raise WorkItemError(f"{where}: front matter at the top (the layout before records)")
        raise WorkItemError(f"{where}: no record")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise WorkItemError(f"{where}: record: {exc}") from None
    if not isinstance(meta, dict):
        raise WorkItemError(f"{where}: the record is not a mapping")
    start, end = text.find(BODY_START), text.find(BODY_END)
    if start < 0 or end < start:
        raise WorkItemError(f"{where}: no body marks")
    return meta, text[start + len(BODY_START) : end].strip("\n") + "\n"


def render(meta: dict[str, Any], body: str, title: str = "") -> str:
    """A work item file: the title with what it is and when on one line, the body, then the
    record as a table for people and as YAML in a comment for programs."""
    for mark in (BODY_START, BODY_END, RECORD_START):
        if mark in body:
            raise WorkItemError(f"the text may not contain {mark!r}")
    record = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100)
    if "-->" in record:
        raise WorkItemError("the record may not contain '-->'")
    title = str(meta.get("title") or title or meta.get("id", ""))
    what = f"{meta.get('kind')} {meta.get('version')}"
    when = str(meta.get("created", ""))[:10]
    status = meta.get("status")
    line = " · ".join(str(x) for x in (what, when, status) if x)
    return (
        f"# {title} <sub>{line}</sub>\n\n"
        f"{BODY_START}\n{body.strip(chr(10))}\n{BODY_END}\n\n"
        f"---\n\n{_table(meta)}\n{RECORD_START}\n{record}-->\n"
    )


def _table(meta: dict[str, Any]) -> str:
    def cell(value: Any) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    def refs(items: Any, key: str) -> str:
        out = []
        for x in items or []:
            if isinstance(x, dict):
                text = f"{x.get('kind', '')} `{x.get(key, '')}`".strip()
                out.append(text + (f" ({x['note']})" if x.get("note") else ""))
            else:
                out.append(f"`{x}`")
        return "; ".join(out)

    version = f"`{meta.get('kind') == CHARTER and 'charter-' or ''}v{meta.get('version')}`"
    if meta.get("based_on"):
        version += f", based on `{meta['based_on']}`"
    made = meta.get("made_with")
    rows = [
        ("Work item", f"`{meta.get('id', '')}`"),
        ("Version", version),
        ("Charter", f"`{meta['charter']}`" if meta.get("charter") else ""),
        ("Status", meta.get("status", "")),
        ("Author", meta.get("author", "")),
        ("Created", str(meta.get("created", "")).replace("T", " ")),
        ("Drafted with", made.get("backend", "") if isinstance(made, dict) else ""),
        ("Links", refs(meta.get("links"), "ref")),
        ("Anchors", refs(meta.get("anchors"), "node")),
        ("Relates to", refs(meta.get("relates_to"), "id")),
    ]
    lines = ["| Record | |", "|---|---|"]
    lines += [f"| {k} | {cell(v)} |" for k, v in rows if v]
    return "\n".join(lines) + "\n"


def find_directory(start: Path) -> Path:
    """The work items directory for ``start``: the nearest ``.work-items/`` in it or a parent;
    else ``.work-items/`` at the root of the repository it is in (made on first write); else
    ``.work-items/`` in ``start`` itself."""
    start = start.resolve()
    if start.is_file():
        start = start.parent
    for d in (start, *start.parents):
        if (d / DIR_NAME).is_dir():
            return d / DIR_NAME
    for d in (start, *start.parents):
        if (d / ".git").exists():
            return d / DIR_NAME
    return start / DIR_NAME


def title_of(root: Path, item_id: str) -> str:
    """A work item's title, for the person to read; its id when it cannot be read."""
    try:
        return WorkItemStore(root).item(item_id).title
    except (WorkItemError, OSError):
        return item_id


class WorkItemStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.problems: list[str] = []  # why items were skipped by the last items()

    # ---- reading -------------------------------------------------------------------------
    def items(self, status: str | None = None) -> list[WorkItem]:
        """Work items, most recently changed first; items that cannot be read are skipped
        (``problems`` says why)."""
        self.problems: list[str] = []
        found = []
        if not self.root.is_dir():
            return []
        for d in sorted(self.root.iterdir()):
            if not d.is_dir() or not _ID_RE.match(d.name):
                continue
            try:
                item = self.item(d.name)
            except WorkItemError as exc:
                self.problems.append(str(exc))
                continue
            if status is None or item.status == status:
                found.append(item)
        found.sort(key=lambda i: i.updated, reverse=True)
        return found

    def item(self, item_id: str) -> WorkItem:
        path = self._dir(item_id)
        if not path.is_dir():
            raise WorkItemError(f"no work item {item_id!r}")
        charters = [self._read(item_id, f) for f in path.iterdir() if _CHARTER_RE.match(f.name)]
        if not charters:
            if any(_OLD_VERSION_RE.match(f.name) for f in path.iterdir()):
                raise WorkItemError(f"{item_id}: the layout before charters (v1-*.md at its root)")
            raise WorkItemError(f"{item_id}: no charter")
        charters.sort(key=_order)
        title = charters[-1].title
        folder = path / ITERATIONS_DIR
        iterations = []
        if folder.is_dir():
            for f in folder.iterdir():
                if _ITERATION_RE.match(f.name):
                    iterations.append(self._read(item_id, f, title))
        iterations.sort(key=_order)
        return WorkItem(item_id, path, charters, iterations)

    def version(self, item_id: str, ref: str | None = None) -> Version:
        """A file by its ref (``charter-v1-0c4e``, ``v2-a91b``, with or without ``.md``), or
        the current one: the latest iteration, else the charter."""
        item = self.item(item_id)
        if ref is None:
            return item.iteration or item.charter
        return self._find(item, str(ref))

    def charter(self, item_id: str, ref: str | int | None = None) -> Version:
        """A charter version by ref or number; the latest by default."""
        item = self.item(item_id)
        return item.charter if ref is None else self._find(item, ref, item.charters)

    def iteration(self, item_id: str, ref: str | int | None = None) -> Version:
        """An iteration by ref or number; the latest by default."""
        item = self.item(item_id)
        if ref is None:
            if item.iteration is None:
                raise WorkItemError(f"{item_id}: no iterations yet")
            return item.iteration
        return self._find(item, ref, item.iterations)

    def _find(self, item: WorkItem, ref: str | int, among: list[Version] | None = None) -> Version:
        among = item.files if among is None else among
        if isinstance(ref, int) or str(ref).isdigit():
            matches = [v for v in among if v.number == int(ref)]
        else:
            stem = str(ref).removesuffix(".md").rsplit("/", 1)[-1]
            matches = [v for v in among if v.ref == stem]
        if not matches:
            raise WorkItemError(f"{item.id}: no version {ref!r}")
        return matches[-1]

    def _read(self, item_id: str, f: Path, item_title: str = "") -> Version:
        name = f.name if f.parent.name != ITERATIONS_DIR else f"{ITERATIONS_DIR}/{f.name}"
        where = f"{item_id}/{name}"
        meta, body = parse(f.read_text(encoding="utf-8"), where)
        kind = CHARTER if _CHARTER_RE.match(f.name) else ITERATION
        number = int((_CHARTER_RE.match(f.name) or _ITERATION_RE.match(f.name)).group(1))
        if meta.get("kind") != kind:
            raise WorkItemError(f"{where}: kind is not {kind}")
        if meta.get("id") != item_id:
            raise WorkItemError(f"{where}: id {meta.get('id')!r} does not match its directory")
        if meta.get("version") != number:
            raise WorkItemError(f"{where}: version {meta.get('version')!r} does not match")
        return Version(item_id, name, meta, body, f, item_title)

    def _dir(self, item_id: str) -> Path:
        if not _ID_RE.match(item_id):
            raise WorkItemError(f"not a work item id: {item_id!r}")
        return self.root / item_id

    # ---- writing (new files only) --------------------------------------------------------
    def create(self, title: str, body: str | None = None, author: str = "", **meta: Any) -> Version:
        """A new work item with the first version of its charter (no iterations yet)."""
        title = title.strip()
        if not title:
            raise WorkItemError("a work item needs a title")
        try:
            item_id = unique_id(self.root, f"{dt.date.today().isoformat()}-{slug(title)}")
        except FileExistsError:
            raise WorkItemError("could not pick a free work item id") from None
        text = body if body is not None else TEMPLATE.format(intent="")
        return self._write(item_id, CHARTER, 1, None, text, author, {"title": title, **meta})

    def revise_charter(
        self,
        item_id: str,
        body: str,
        author: str = "",
        based_on: str | None = None,
        title: str | None = None,
        **meta: Any,
    ) -> Version:
        """A new charter version, numbered after the newest. Fields not given are carried over
        from the version it is based on (default: the latest)."""
        item = self.item(item_id)
        base = self._find(item, based_on, item.charters) if based_on else item.charter
        carried = {k: base.meta[k] for k in _FIELDS[CHARTER] if k in base.meta}
        number = max(v.number for v in item.charters) + 1
        fields = {**carried, "title": (title or "").strip() or base.title, **meta}
        return self._write(item_id, CHARTER, number, base.ref, body, author, fields)

    def add_iteration(
        self,
        item_id: str,
        body: str,
        author: str = "",
        based_on: str | None = None,
        status: str | None = None,
        **meta: Any,
    ) -> Version:
        """A new iteration, numbered after the newest, written against the latest charter.
        ``links`` and the status are carried over from the iteration it is based on (default:
        the latest, if there is one)."""
        item = self.item(item_id)
        base = self._find(item, based_on, item.iterations) if based_on else item.iteration
        carried = {k: base.meta[k] for k in _FIELDS[ITERATION] if base and k in base.meta}
        number = max((v.number for v in item.iterations), default=0) + 1
        fields = {
            **carried,
            "charter": item.charter.ref,
            "status": status or (base.status if base else "open"),
            **meta,
        }
        return self._write(
            item_id, ITERATION, number, base.ref if base else None, body, author, fields, item.title
        )

    def _write(
        self,
        item_id: str,
        kind: str,
        number: int,
        based_on: str | None,
        body: str,
        author: str,
        extra: dict[str, Any],
        item_title: str = "",
    ) -> Version:
        extra = dict(extra)
        meta: dict[str, Any] = {"id": item_id, "kind": kind, "version": number}
        if based_on:
            meta["based_on"] = based_on
        if kind == CHARTER:
            meta["title"] = extra.pop("title")
        else:
            meta["charter"] = extra.pop("charter")
            status = extra.pop("status", "open")
            if status not in STATUSES:
                raise WorkItemError(f"status is one of {', '.join(STATUSES)}, not {status!r}")
            meta["status"] = status
            if status == PAUSED and not any(
                isinstance(x, dict) and x.get("kind") == "revision"
                for x in extra.get("links") or []
            ):
                raise WorkItemError(
                    "a paused iteration names its resume point: a link of kind revision "
                    "(<repository>@<branch, commit or tag>)"
                )
        unknown = set(extra) - {*_FIELDS[kind], "made_with"}
        if unknown:
            raise WorkItemError(f"unknown fields for a {kind}: {sorted(unknown)}")
        meta |= {"author": author, "created": now()}
        for key in _FIELDS[kind]:
            meta[key] = list(extra.get(key) or [])
        if extra.get("made_with"):
            meta["made_with"] = extra["made_with"]
        directory = self._dir(item_id)
        if kind == CHARTER:
            text = render(meta, body)
            path = write_new(directory, number, "md", text, prefix="charter-")
        else:
            text = render(meta, body, item_title)
            path = write_new(directory / ITERATIONS_DIR, number, "md", text)
        return self._read(item_id, path, item_title)

    # ---- one file to send ----------------------------------------------------------------
    def export(self, item_id: str) -> str:
        """A work item's charter versions and iterations as one Markdown text, to send outside
        git."""
        item = self.item(item_id)
        return "".join(f"{EXPORT_MARK.format(v.name)}\n{v.text()}" for v in item.files)

    def import_text(self, text: str) -> tuple[str, list[str]]:
        """Add the files in an exported text: (item id, the file names added). A file already
        here is skipped; the same file name with other content is refused."""
        marks = list(_EXPORT_RE.finditer(text))
        if not marks:
            raise WorkItemError("not an exported work item")
        parts = []
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            parts.append((m.group(1), text[m.end() + 1 : end]))
        ids = {parse(body, name)[0].get("id") for name, body in parts}
        if len(ids) != 1 or not _ID_RE.match(str(next(iter(ids)))):
            raise WorkItemError("an export holds one work item")
        item_id = str(ids.pop())
        for name, body in parts:  # check everything before writing anything
            base = name.rsplit("/", 1)[-1]
            charter = name == base and _CHARTER_RE.match(base)
            m = charter or (name.startswith(f"{ITERATIONS_DIR}/") and _ITERATION_RE.match(base))
            if not m:
                raise WorkItemError(f"not a work item file name: {name!r}")
            meta = parse(body, name)[0]
            kind = CHARTER if charter else ITERATION
            if meta.get("kind") != kind or meta.get("version") != int(m.group(1)):
                raise WorkItemError(f"{name}: not version {m.group(1)} of a {kind}")
        added = []
        for name, body in parts:
            existing = self._dir(item_id) / name
            if existing.exists():
                if existing.read_text(encoding="utf-8") != body:
                    raise WorkItemError(f"{item_id}/{name} differs from the one here")
                continue
            self._read(item_id, write_exclusive(existing, body))
            added.append(name)
        return item_id, added


def _order(v: Version) -> tuple[int, str, str]:
    return (v.number, str(v.meta.get("created", "")), v.name)
