"""The parts catalog (no Qt): reusable parts of job definitions as immutable version files.

A part is one piece a job definition is built from: a named query, a parameter set, a context
template, a traversal plan, a context policy, a prompt, an output schema, or a whole job
definition. Parts are found on a search path, nearest first (decided 2026-12-02):

1. ``work item``: the current work item's own, ``.work-items/<id>/jobs/``;
2. ``project``: the project's reusable parts, ``jobs/`` at the repository root;
3. ``shared``: codegraph's shared parts (read only here).

A name found in an earlier place hides the same name further down the path. Each place holds
one directory per kind, one per part, and one file per version, written once and never changed,
as for work items (the user does all the git)::

    jobs/
      query/
        callers-of-class/
          v1-0c4e.yaml
          v2-a91b.yaml
      context-policy/
        two-classes-back/
          v1-77d0.yaml

A version file is YAML. The app owns the envelope; ``spec`` is the part itself, in codegraph's
format (its brief items 3, 5, 12 and 14), which the app passes through unchanged::

    kind: query
    name: callers-of-class
    version: 2
    based_on: v1-0c4e
    author: Ada
    created: 2026-12-02T09:30:00-06:00
    notes: |
      What it is for, and what was learned using it.
    made_with: {backend: Claude (claude-opus-5-5)}
    spec:
      cypher: MATCH ...

A reference names a part's latest version (``callers-of-class``, the highest number) or pins
one (``callers-of-class@v2-a91b``). Two files with the latest number, after a merge of separate
branches, are a tie: it is reported, not guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from graphkit_core.versioned import VERSION, newest, now, version_re, write_new

KINDS = (
    "job",
    "query",
    "parameter-set",
    "context-template",
    "traversal-plan",
    "context-policy",
    "prompt",
    "output-schema",
)
ORIGINS = ("work item", "project", "shared")
WRITABLE = ("work item", "project")
DIR_NAME = "jobs"

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_VERSION_RE = version_re("yaml")
_REF_RE = re.compile(rf"^([a-z0-9][a-z0-9-]{{0,63}})(?:@({VERSION}))?$")
_ENVELOPE = ("kind", "name", "version", "based_on", "author", "created", "notes", "made_with")


class PartsError(ValueError):
    pass


def parse_ref(ref: str) -> tuple[str, str | None]:
    """``name`` or ``name@v3-7c1e`` -> (name, version or None)."""
    m = _REF_RE.match(ref.strip())
    if not m:
        raise PartsError(f"not a part reference: {ref!r} (name or name@v<n>-<4 hex>)")
    return m.group(1), m.group(2)


@dataclass(frozen=True)
class PartVersion:
    kind: str
    name: str
    version: str  # v<n>-<hex>, the file name without .yaml
    origin: str
    meta: dict[str, Any]
    path: Path

    @property
    def number(self) -> int:
        return int(self.meta["version"])

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"

    @property
    def notes(self) -> str:
        return str(self.meta.get("notes") or "")

    @property
    def spec(self) -> Any:
        return self.meta.get("spec")

    @property
    def label(self) -> str:
        """For lists: "v2 (a91b) 2026-12-02 Ada"."""
        n, suffix = self.version.split("-", 1)
        when = str(self.meta.get("created", ""))[:10]
        who = str(self.meta.get("author", ""))
        return " ".join(p for p in (f"{n} ({suffix})", when, who) if p)

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")


@dataclass
class Part:
    """One named part in one place on the search path, with its versions (oldest first)."""

    kind: str
    name: str
    origin: str
    path: Path
    versions: list[PartVersion] = field(default_factory=list)
    hides: list[str] = field(default_factory=list)  # places further down with the same name

    @property
    def tie(self) -> list[PartVersion]:
        """The versions sharing the highest number, when there is more than one."""
        same = newest(self.versions, lambda v: v.number)
        return same if len(same) > 1 else []

    @property
    def latest(self) -> PartVersion:
        tie = self.tie
        if tie:
            names = ", ".join(v.version for v in tie)
            raise PartsError(
                f"{self.kind} {self.name!r} ({self.origin}): {names} are both the latest "
                "(versions saved on separate branches); pin one, or save a version based on one"
            )
        return self.versions[-1]

    def version(self, version: str) -> PartVersion:
        for v in self.versions:
            if v.version == version:
                return v
        raise PartsError(f"{self.kind} {self.name!r} ({self.origin}) has no version {version}")


class PartsCatalog:
    """The parts on a search path: ``places`` maps an origin (``ORIGINS``) to its directory,
    nearest first; a place that does not exist yet is simply empty."""

    def __init__(self, places: dict[str, Path]) -> None:
        unknown = set(places) - set(ORIGINS)
        if unknown:
            raise PartsError(f"unknown places {sorted(unknown)}")
        self.places = {o: Path(places[o]) for o in ORIGINS if places.get(o)}
        self.problems: list[str] = []  # why files were skipped by the last parts()

    # ---- reading -------------------------------------------------------------------------
    def parts(self, kind: str | None = None) -> list[Part]:
        """Every visible part (a name nearer on the path hides the same name further down),
        by kind then name. Files that cannot be read are skipped; ``problems`` says why."""
        if kind is not None:
            _check_kind(kind)
        self.problems = []
        seen: dict[tuple[str, str], Part] = {}
        for origin, root in self.places.items():
            for k in (kind,) if kind else KINDS:
                d = root / k
                if not d.is_dir():
                    continue
                for p in sorted(d.iterdir()):
                    if not p.is_dir() or not _NAME_RE.match(p.name):
                        continue
                    if (k, p.name) in seen:
                        seen[(k, p.name)].hides.append(origin)
                        continue
                    part = self._load(k, p.name, origin, p)
                    if part.versions:
                        seen[(k, p.name)] = part
        return sorted(seen.values(), key=lambda p: (KINDS.index(p.kind), p.name))

    def part(self, kind: str, name: str, origin: str | None = None) -> Part:
        """The visible part with this name (or the one in ``origin``)."""
        _check_kind(kind)
        if not _NAME_RE.match(name):
            raise PartsError(f"not a part name: {name!r} (lower case, digits and dashes)")
        for o, root in self.places.items():
            if origin is not None and o != origin:
                continue
            d = root / kind / name
            if d.is_dir():
                part = self._load(kind, name, o, d)
                if part.versions:
                    return part
        where = f" in {origin}" if origin else ""
        raise PartsError(f"no {kind} {name!r}{where}")

    def resolve(self, kind: str, ref: str) -> PartVersion:
        """A reference (``name`` or ``name@v3-7c1e``) to the version it means."""
        name, version = parse_ref(ref)
        part = self.part(kind, name)
        return part.version(version) if version else part.latest

    def _load(self, kind: str, name: str, origin: str, d: Path) -> Part:
        part = Part(kind, name, origin, d)
        for f in d.iterdir():
            if not _VERSION_RE.match(f.name):
                continue
            try:
                part.versions.append(self._read(kind, name, origin, f))
            except PartsError as exc:
                self.problems.append(str(exc))
        part.versions.sort(key=lambda v: (v.number, str(v.meta.get("created", "")), v.version))
        return part

    @staticmethod
    def _read(kind: str, name: str, origin: str, f: Path) -> PartVersion:
        where = f"{origin}: {kind}/{name}/{f.name}"
        try:
            meta = yaml.safe_load(f.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise PartsError(f"{where}: {exc}") from None
        if not isinstance(meta, dict):
            raise PartsError(f"{where}: not a YAML mapping")
        number = int(_VERSION_RE.match(f.name).group(1))
        for key, want in (("kind", kind), ("name", name), ("version", number)):
            if meta.get(key) != want:
                raise PartsError(f"{where}: {key} is {meta.get(key)!r}, not {want!r}")
        return PartVersion(kind, name, f.name[:-5], origin, meta, f)

    # ---- writing (new files only) --------------------------------------------------------
    def save(
        self,
        kind: str,
        name: str,
        spec: Any,
        notes: str,
        origin: str = "project",
        author: str = "",
        based_on: str | None = None,
        made_with: dict[str, str] | None = None,
    ) -> PartVersion:
        """A new version of a part in ``origin`` (v1 for a new name). ``based_on`` is a version
        in the same place (default: its latest); it is required while two versions tie."""
        _check_kind(kind)
        if not _NAME_RE.match(name):
            raise PartsError(f"not a part name: {name!r} (lower case, digits and dashes)")
        if origin not in WRITABLE:
            raise PartsError(f"parts are saved to {' or '.join(WRITABLE)}, not {origin!r}")
        if origin not in self.places:
            raise PartsError(f"no {origin} directory here")
        if not notes.strip():
            raise PartsError("a part needs notes: what it is for")
        d = self.places[origin] / kind / name
        try:
            existing: Part | None = self.part(kind, name, origin)
        except PartsError:
            existing = None
        meta: dict[str, Any] = {"kind": kind, "name": name, "version": 1}
        if existing:
            base = existing.version(based_on) if based_on else existing.latest
            meta["version"] = max(v.number for v in existing.versions) + 1
            meta["based_on"] = base.version
        elif based_on:
            raise PartsError(f"no {kind} {name!r} in {origin} to base a version on")
        meta |= {"author": author, "created": now(), "notes": notes.strip() + "\n"}
        if made_with:
            meta["made_with"] = made_with
        meta["spec"] = spec
        text = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100)
        try:
            path = write_new(d, meta["version"], "yaml", text)
        except FileExistsError as exc:
            raise PartsError(str(exc)) from None
        return self._read(kind, name, origin, path)


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise PartsError(f"kind is one of {', '.join(KINDS)}, not {kind!r}")


def project_places(
    work_items_root: Path, item_id: str | None = None, shared: Path | str | None = None
) -> dict[str, Path]:
    """The search path for a project whose work items are in ``work_items_root``: the work
    item's own ``jobs/`` (when one is open), ``jobs/`` beside the work items directory (the
    repository root), and the shared directory when one is set."""
    root = Path(work_items_root)
    places: dict[str, Path] = {}
    if item_id:
        places["work item"] = root / item_id / DIR_NAME
    places["project"] = root.parent / DIR_NAME
    if shared:
        places["shared"] = Path(shared).expanduser()
    return places
