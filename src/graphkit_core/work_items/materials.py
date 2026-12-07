"""A work item's materials (no Qt): documents and clips kept with their provenance.

A material is text the work item's people collected: an excerpt of a blog post describing an
error, a feature request, a clip from literature, a crash log, a snippet of code. It is feedstock
for the chats (read through tools, in pages) and a citation for a later dossier.

Text formats (``FORMATS``): what a model reads natively. One exception, ``native.NATIVE``:
a project's own native files (FreeCAD documents), kept byte for byte so test scripts and the
application can open them; a model reads a text view of them instead. Each material is a directory
holding its content, written once and never changed, and its provenance in immutable version
files (``versioned``), so notes, summary, tags and anchors can grow while the content stays as
captured::

    .work-items/
      .gitignore                          # written by the app: */materials/private/
      2026-12-02-pad-callers-sweep-7f3a/
        materials/
          private/                        # new materials: kept out of git by default
            2026-12-03-crash-on-pad-recompute-3f1a/
              content.log
              v1-77d0.yaml
          2026-12-03-sketch-solver-notes-0b2c/   # shared (moved out of private/)
            content.md
            v1-1d2e.yaml
            v2-a4c0.yaml

A provenance version::

    id: 2026-12-03-crash-on-pad-recompute-3f1a
    kind: material
    work_item: 2026-12-02-pad-callers-sweep-7f3a
    version: 2
    based_on: v1-77d0
    title: Crash on Pad recompute
    label: Pad recompute crash     # optional, at most LABEL_MAX characters
    type: log                      # TYPES
    origin: {url: https://..., note: ...}   # where it came from: url, file, lines, commit, command
    captured: 2026-12-03T10:02:11-06:00     # when the content was taken (v1's time)
    author: Ada
    created: 2026-12-03T11:40:00-06:00      # when this version was written
    content: content.log
    sha256: 9f2c...
    rights: excerpt; cite with the link
    why: The crash the sweep should explain.
    summary: Segfault in Part::Feature::execute after Pad on a sketch with a gap.
    tags: [crash, pad]
    anchors: [{node: "Function:Part::Feature::execute"}]
    corrections:                   # optional: what the content gets wrong, oldest first
      - {text: "Q3 is wrong: the document is recomputed at the end.", author: Bo, created: ...}
    shared: false
    made_with: {backend: Claude (claude-opus-5-5)}

The app does not fetch URLs: text is pasted or imported, and the URL recorded as its origin.
Imported files record their name only, never the path they came from, unless they are in the
repository: then the editor records the repository-relative path, the lines and the commit (D18).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from graphkit_core.versioned import (
    is_version_name,
    newest,
    now,
    slug,
    unique_id,
    version_re,
    write_exclusive,
    write_exclusive_bytes,
    write_new,
)
from graphkit_core.work_items.native import NATIVE, NativeError, check_native, text_view

KIND = "material"
TYPES = (
    "excerpt",
    "web-page",
    "literature",
    "log",
    "note",
    "feature-request",
    "code",
    "test-case",  # a file that reproduces or checks a behaviour (.csg, .scad, .FCStd...)
    "file",
)
LABEL_MAX = 40  # a material's short label, for trees and lists (the title stays complete)
# Text formats a model reads natively; no PDF, images or HTML for now (decided 2026-12-03).
FORMATS = (
    "md",
    "txt",
    "log",
    "yaml",
    "yml",
    "json",
    "toml",
    "csv",
    "tsv",
    "rst",
    "ini",
    "cfg",
    "xml",
    "diff",
    "patch",
    "py",
    "c",
    "h",
    "cc",
    "cpp",
    "cxx",
    "hpp",
    "js",
    "ts",
    "sh",
    "cmake",
    "scad",  # OpenSCAD source
    "csg",  # OpenSCAD's CSG export, which FreeCAD imports
    "fcmacro",  # a FreeCAD macro (Python)
    "fcmat",  # a FreeCAD material card (YAML)
)
DIR_NAME = "materials"
PRIVATE = "private"
GITIGNORE_LINE = f"/*/{DIR_NAME}/{PRIVATE}/"
PAGE_LINES = 200
_VERSION_RE = version_re("yaml")
_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+-[0-9a-f]{4}$")
_CHANGEABLE = ("title", "label", "type", "origin", "rights", "why", "summary", "tags", "anchors")


class MaterialError(ValueError):
    pass


@dataclass(frozen=True)
class MaterialVersion:
    name: str  # v<n>-<hex>
    meta: dict[str, Any]
    path: Path

    @property
    def number(self) -> int:
        return int(self.meta["version"])


@dataclass
class Material:
    id: str
    item_id: str
    path: Path
    versions: list[MaterialVersion] = field(default_factory=list)  # oldest first

    @property
    def latest(self) -> MaterialVersion:
        return self.versions[-1]

    @property
    def meta(self) -> dict[str, Any]:
        return self.latest.meta

    @property
    def title(self) -> str:
        return str(self.meta.get("title", ""))

    @property
    def shared(self) -> bool:
        return self.path.parent.name != PRIVATE

    @property
    def tie(self) -> list[MaterialVersion]:
        same = newest(self.versions, lambda v: v.number)
        return same if len(same) > 1 else []

    @property
    def content_path(self) -> Path:
        return self.path / str(self.meta.get("content", ""))

    @property
    def native(self) -> bool:
        """The content is a native file (kept as bytes); ``text()`` is a view of it."""
        return self.content_path.suffix.lower().lstrip(".") in NATIVE

    def text(self) -> str:
        if self.native:
            return text_view(self.content_path.read_bytes(), self.content_path.suffix)
        return self.content_path.read_text(encoding="utf-8")

    def page(self, offset: int = 1, limit: int = PAGE_LINES) -> dict[str, Any]:
        """Lines ``offset`` (from 1) to ``offset + limit - 1`` of the content, and where the next
        page starts (None at the end)."""
        offset, limit = max(1, int(offset)), max(1, int(limit))
        lines = self.text().splitlines()
        part = lines[offset - 1 : offset - 1 + limit]
        end = offset - 1 + len(part)
        return {
            "text": "\n".join(part),
            "lines": f"{offset}-{end}" if part else "none",
            "total_lines": len(lines),
            "next_offset": end + 1 if end < len(lines) else None,
        }

    def label(self) -> str:
        where = "" if self.shared else "  [private]"
        return f"{self.title}  ({self.meta.get('type', '')}){where}"


def check_text(text: str, where: str = "") -> str:
    if "\x00" in text:
        raise MaterialError(f"{where}: not text (it holds NUL bytes); only text formats for now")
    return text


def check_label(label: str) -> str:
    label = " ".join(str(label or "").split())
    if len(label) > LABEL_MAX:
        raise MaterialError(f"a label is at most {LABEL_MAX} characters: {label!r}")
    return label


def check_format(fmt: str, native: bool = False) -> str:
    """``fmt`` lowercased, if it can be kept as a material (native files only if ``native``)."""
    fmt = fmt.lower().lstrip(".")
    if fmt not in FORMATS and not (native and fmt in NATIVE):
        allowed = ", ".join(FORMATS + (tuple(NATIVE) if native else ()))
        raise MaterialError(f"{fmt or '(none)'} is not kept as a material; use one of: {allowed}")
    return fmt


class Materials:
    """The materials of the work items in ``root`` (the work items directory)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.problems: list[str] = []

    # ---- reading -------------------------------------------------------------------------
    def list(self, item_id: str) -> list[Material]:
        """A work item's materials, shared and private, by capture time. Unreadable ones are
        skipped; ``problems`` says why."""
        self.problems = []
        found = []
        for d in self._dirs(item_id):
            try:
                found.append(self._load(item_id, d))
            except MaterialError as exc:
                self.problems.append(str(exc))
        found.sort(key=lambda m: (str(m.versions[0].meta.get("captured", "")), m.id))
        return found

    def material(self, item_id: str, material_id: str) -> Material:
        for d in self._dirs(item_id):
            if d.name == material_id:
                return self._load(item_id, d)
        raise MaterialError(f"{item_id}: no material {material_id!r}")

    def _dirs(self, item_id: str) -> list[Path]:
        base = self._base(item_id)
        out = []
        for parent in (base, base / PRIVATE):
            if parent.is_dir():
                out += [d for d in sorted(parent.iterdir()) if d.is_dir() and _ID_RE.match(d.name)]
        return out

    def _base(self, item_id: str) -> Path:
        if not _ID_RE.match(item_id):
            raise MaterialError(f"not a work item id: {item_id!r}")
        return self.root / item_id / DIR_NAME

    def _load(self, item_id: str, d: Path) -> Material:
        m = Material(d.name, item_id, d)
        for f in d.iterdir():
            if not _VERSION_RE.match(f.name):
                continue
            where = f"{item_id}/{DIR_NAME}/{d.name}/{f.name}"
            try:
                meta = yaml.safe_load(f.read_text(encoding="utf-8"))
            except yaml.YAMLError as exc:
                raise MaterialError(f"{where}: {exc}") from None
            if not isinstance(meta, dict) or meta.get("kind") != KIND:
                raise MaterialError(f"{where}: not a material version")
            if meta.get("id") != d.name or meta.get("version") != int(
                _VERSION_RE.match(f.name).group(1)
            ):
                raise MaterialError(f"{where}: id or version does not match its file")
            m.versions.append(MaterialVersion(f.name[:-5], meta, f))
        if not m.versions:
            raise MaterialError(f"{item_id}/{DIR_NAME}/{d.name}: no versions")
        m.versions.sort(key=lambda v: (v.number, str(v.meta.get("created", "")), v.name))
        if not m.content_path.is_file():
            raise MaterialError(f"{item_id}/{DIR_NAME}/{d.name}: content file missing")
        return m

    # ---- writing (new files only) --------------------------------------------------------
    def add(
        self,
        item_id: str,
        title: str,
        text: str | bytes,
        fmt: str = "md",
        type: str = "excerpt",  # noqa: A002 - the material's type, as in its file
        origin: dict[str, str] | None = None,
        why: str = "",
        summary: str = "",
        rights: str = "",
        tags: list[str] | None = None,
        anchors: list[dict[str, str]] | None = None,
        author: str = "",
        made_with: dict[str, str] | None = None,
        shared: bool = False,
        label: str = "",
    ) -> Material:
        """Keep ``text`` as a new material (private unless ``shared``). ``text`` is bytes for
        a native format (``native.NATIVE``)."""
        title = title.strip()
        if not title:
            raise MaterialError("a material needs a title")
        if type not in TYPES:
            raise MaterialError(f"type is one of {', '.join(TYPES)}, not {type!r}")
        label = check_label(label)
        fmt = check_format(fmt, native=isinstance(text, bytes))
        if isinstance(text, bytes):
            try:
                data = check_native(text, fmt, title)
            except NativeError as exc:
                raise MaterialError(str(exc)) from None
        else:
            data = check_text(text, title).encode("utf-8")
        if not (self.root / item_id).is_dir():
            raise MaterialError(f"no work item {item_id!r}")
        parent = self._base(item_id) if shared else self._base(item_id) / PRIVATE
        if not shared:
            self.ensure_gitignore()
        parent.mkdir(parents=True, exist_ok=True)
        today = dt.date.today().isoformat()
        mid = unique_id(parent, f"{today}-{slug(title, default='material')}")
        d = parent / mid
        content = f"content.{fmt}"
        if isinstance(text, bytes):
            write_exclusive_bytes(d / content, data)
        else:
            write_exclusive(d / content, text)
        meta: dict[str, Any] = {
            "id": mid,
            "kind": KIND,
            "work_item": item_id,
            "version": 1,
            "title": title,
            **({"label": label} if label else {}),
            "type": type,
            "origin": dict(origin or {}),
            "captured": now(),
            "author": author,
            "created": now(),
            "content": content,
            "sha256": hashlib.sha256(data).hexdigest(),
            "rights": rights.strip(),
            "why": why.strip(),
            "summary": summary.strip(),
            "tags": list(tags or []),
            "anchors": list(anchors or []),
            "shared": shared,
        }
        if made_with:
            meta["made_with"] = made_with
        write_new(d, 1, "yaml", _dump(meta))
        return self._load(item_id, d)

    def import_file(self, item_id: str, path: Path, **meta: Any) -> Material:
        """Keep a text file's content (or a native file's bytes) as a material; its origin
        records the file name only."""
        path = Path(path)
        fmt = check_format(path.suffix, native=True)
        if fmt in NATIVE:
            text: str | bytes = path.read_bytes()
        else:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise MaterialError(f"{path.name}: not UTF-8 text") from None
        origin = {"file": path.name, **meta.pop("origin", {})}
        meta.setdefault("type", "log" if fmt == "log" else "file")
        return self.add(
            item_id, meta.pop("title", None) or path.stem, text, fmt, origin=origin, **meta
        )

    def annotate(
        self,
        item_id: str,
        material_id: str,
        author: str = "",
        based_on: str | None = None,
        made_with: dict[str, str] | None = None,
        correction: str = "",
        **changes: Any,
    ) -> Material:
        """A new provenance version: ``changes`` to title, type, origin, rights, why, summary,
        tags or anchors; the rest is carried over from ``based_on`` (default: the latest).

        ``correction``: what the content gets wrong. The content is never changed; corrections
        are added to the provenance (``corrections``, oldest first) and shown with the content.
        """
        if correction.strip():
            m = self.material(item_id, material_id)
            base = (
                next((v for v in m.versions if v.name == based_on), None) if based_on else m.latest
            )
            earlier = list((base.meta if base else {}).get("corrections") or [])
            changes["corrections"] = [
                *earlier,
                {"text": correction.strip(), "author": author, "created": now()},
            ]
        elif not changes:
            raise MaterialError("nothing to change")
        wrong = sorted(set(changes) - {*_CHANGEABLE, "corrections"})
        if wrong:
            raise MaterialError(f"cannot change {', '.join(wrong)} (only {', '.join(_CHANGEABLE)})")
        if "type" in changes and changes["type"] not in TYPES:
            raise MaterialError(f"type is one of {', '.join(TYPES)}")
        if "label" in changes:
            changes["label"] = check_label(changes["label"])
        return self._new_version(item_id, material_id, author, based_on, made_with, changes)

    def share(self, item_id: str, material_id: str, author: str = "") -> Material:
        """Move a private material out of ``private/`` (git sees it from now on) and record it
        in a new version."""
        m = self.material(item_id, material_id)
        if m.shared:
            return m
        target = self._base(item_id) / m.id
        if target.exists():
            raise MaterialError(f"{target} exists already")
        shutil.move(str(m.path), str(target))
        return self._new_version(item_id, m.id, author, None, None, {"shared": True})

    def _new_version(
        self,
        item_id: str,
        material_id: str,
        author: str,
        based_on: str | None,
        made_with: dict[str, str] | None,
        changes: dict[str, Any],
    ) -> Material:
        m = self.material(item_id, material_id)
        if based_on is not None and not is_version_name(based_on):
            raise MaterialError(f"not a version: {based_on!r}")
        base = next((v for v in m.versions if v.name == based_on), None) if based_on else m.latest
        if base is None:
            raise MaterialError(f"{material_id}: no version {based_on}")
        number = max(v.number for v in m.versions) + 1
        meta = {**base.meta, **changes}
        meta.update(version=number, based_on=base.name, author=author, created=now())
        meta.pop("made_with", None)
        if made_with:
            meta["made_with"] = made_with
        order = ["id", "kind", "work_item", "version", "based_on"]
        meta = {k: meta[k] for k in order if k in meta} | {
            k: v for k, v in meta.items() if k not in order
        }
        write_new(m.path, number, "yaml", _dump(meta))
        return self._load(item_id, m.path)

    def ensure_gitignore(self) -> Path:
        """The work items directory's .gitignore keeps every ``materials/private/`` out of git."""
        path = self.root / ".gitignore"
        self.root.mkdir(parents=True, exist_ok=True)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if GITIGNORE_LINE not in text.splitlines():
            head = "" if not text or text.endswith("\n") else "\n"
            note = "# private materials stay on this machine (qt-graphkit-app)\n"
            path.write_text(text + head + note + GITIGNORE_LINE + "\n", encoding="utf-8")
        return path


def _dump(meta: dict[str, Any]) -> str:
    return yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100)
