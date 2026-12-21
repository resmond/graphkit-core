"""Node text: the text a node stands for, as Markdown, for a read-only viewer beside it.

Most nodes have none. Those that do are of two kinds:
- **source text**: a range of a file at a revision, e.g. a function's body in the checkout the
  graph was read from (``SourceText``);
- **built text**: text made from the node's own data, e.g. a FreeCAD object's properties as a
  table (``table_markdown``; the provider is the host plug-in's, which can read the object).

A provider answers two questions. ``state(node)`` is cheap, for menus: has the node text,
and if it should but cannot be read, why not. ``text(node)`` reads it. Text is always Markdown,
so formatting can grow later; source text is a fenced code block whose lines carry their line
numbers. A viewer shows at most ``MAX_LINES`` lines at once and scrolls past that.

Nothing here writes: a viewer never edits, and the text is read from git at the graph's
revision (``git show <rev>:<file>``) rather than from the working copy, which may have moved on.
Only when no revision is known is the working copy read, and the text says so.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from graphkit_core.model import Node

MAX_LINES = 40  # lines a viewer shows before it scrolls (a host may offer another value)

LANGUAGES = {
    ".c": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".h": "cpp",
    ".hh": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
    ".inl": "cpp",
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".js": "javascript",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".hal": "hal",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".xml": "xml",
    ".md": "markdown",
    ".scad": "openscad",
}


@dataclass(frozen=True)
class TextState:
    """Whether a node has text: ``available``; when not, ``reason`` says why if it should
    have some (shown on the greyed-out option), and is empty when it simply has none."""

    available: bool
    reason: str = ""

    @property
    def offered(self) -> bool:
        """Show the option at all (enabled or greyed out)."""
        return self.available or bool(self.reason)


NONE = TextState(False)
AVAILABLE = TextState(True)


@dataclass(frozen=True)
class NodeText:
    node_id: str
    title: str  # what the viewer's title bar says
    markdown: str
    lines: int  # lines of text (for sizing: a viewer grows to min(lines, max) lines)
    where: str = ""  # e.g. "src/App/Document.cpp:858-918 @ cbe00e709f"


class TextUnavailable(LookupError):
    pass


class TextProvider(Protocol):
    def state(self, node: Node) -> TextState: ...

    def text(self, node: Node) -> NodeText: ...


class NoText:
    """For sources without text: every node has none."""

    def state(self, node: Node) -> TextState:
        return NONE

    def text(self, node: Node) -> NodeText:
        raise TextUnavailable(f"{node.label}: no text")


def language_of(file: str) -> str:
    return LANGUAGES.get(Path(file).suffix.lower(), "")


def commit_of(revision: str) -> str:
    """The git object name in a ``git describe`` revision (``weekly-2026.12.02-17-gcbe00e709f``
    is ``cbe00e709f``); anything else (a tag, a sha, a branch) is taken as it is."""
    head, sep, tail = revision.rpartition("-g")
    if sep and head and tail and all(c in "0123456789abcdef" for c in tail):
        return tail
    return revision


def fence(text: str) -> str:
    """A code fence longer than any run of backticks in ``text``."""
    longest, run = 0, 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    return "`" * max(3, longest + 1)


def numbered(lines: Sequence[str], first: int) -> str:
    width = len(str(first + len(lines) - 1))
    return "\n".join(f"{n:>{width}}  {line}" for n, line in enumerate(lines, first))


def code_markdown(
    title: str, lines: Sequence[str], first: int, language: str = "", where: str = ""
) -> str:
    """Source lines as Markdown: a heading line, then a fenced block, numbered from ``first``."""
    body = numbered(lines, first)
    f = fence(body)
    head = f"**{title}**" + (f"  \n`{where}`" if where else "")
    return f"{head}\n\n{f}{language}\n{body}\n{f}\n"


MAX_CELL = 120  # characters kept of one table cell


def cell(value: object) -> str:
    """A value as one Markdown table cell: one line, pipes escaped, long values cut."""
    text = " ".join(str(value).split())
    if len(text) > MAX_CELL:
        text = text[: MAX_CELL - 3] + "..."
    return text.replace("\\", "\\\\").replace("|", "\\|")


def table_markdown(
    title: str,
    columns: Sequence[str],
    sections: Sequence[tuple[str, Sequence[Sequence[object]]]],
    where: str = "",
) -> tuple[str, int]:
    """Rows as Markdown tables, one per named section (e.g. a property group), under a
    heading line. Returns the Markdown and its line count (for the viewer's size)."""
    out = [f"**{cell(title)}**" + (f"  \n`{where}`" if where else ""), ""]
    for name, rows in sections:
        if not rows:
            continue
        if name:
            out += [f"*{cell(name)}*", ""]
        out.append("| " + " | ".join(cell(c) for c in columns) + " |")
        out.append("|" + "---|" * len(columns))
        for row in rows:
            cells = [cell(v) for v in row] + [""] * (len(columns) - len(row))
            out.append("| " + " | ".join(cells[: len(columns)]) + " |")
        out.append("")
    md = "\n".join(out)
    return md, len(md.splitlines())


def file_lines(data: bytes) -> list[str]:
    """A file's lines as editors and git count them: at line ends only (``str.splitlines`` also
    breaks at a form feed and other marks, which would shift every number after it)."""
    lines = [line.removesuffix("\r") for line in data.decode("utf-8", "replace").split("\n")]
    return lines[:-1] if lines[-1] == "" else lines


class Git:
    """Reads files from a git checkout at a revision, remembering what it read."""

    def __init__(self, root: Path, run: Callable[..., subprocess.CompletedProcess] | None = None):
        self.root = Path(root).expanduser()
        self._run = run or subprocess.run
        self._files: dict[tuple[str, str], list[str] | None] = {}

    def lines(self, revision: str, file: str) -> list[str] | None:
        """The file's lines at ``revision`` (empty: the working copy); None if not there."""
        key = (revision, file)
        if key not in self._files:
            self._files[key] = self._read(revision, file)
            if len(self._files) > 64:
                del self._files[next(iter(self._files))]
        return self._files[key]

    def _read(self, revision: str, file: str) -> list[str] | None:
        if not revision:
            path = self.path(file)
            return None if path is None else file_lines(path.read_bytes())
        if revision.startswith("-"):  # git would take it for an option
            return None
        out = self._run(
            ["git", "-C", str(self.root), "show", f"{commit_of(revision)}:{file}"],
            capture_output=True,
            timeout=30,
        )
        if out.returncode:
            return None
        return file_lines(out.stdout)

    def ask(self, *args: str) -> bytes | None:
        """What git says to a question (None: it refused). Nothing is fetched or locked."""
        out = self._run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            timeout=60,
            env=os.environ | {"GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"},
        )
        return None if out.returncode else out.stdout

    def path(self, file: str) -> Path | None:
        """The file in the working copy; None if it is not there, or not inside the checkout."""
        path = self.root / file
        if not path.is_file() or not path.resolve().is_relative_to(self.root.resolve()):
            return None
        return path

    def working(self, file: str) -> list[str] | None:
        """The working copy's lines as they are now (never remembered: it is being edited)."""
        return self._read("", file)


WHOLE_LINES = 2000  # a whole file's text is cut here (generated files run to tens of thousands)


@dataclass(frozen=True)
class SourceFields:
    """Which node properties say where its text is, and which node types have any."""

    types: frozenset[str] = frozenset()  # empty: any node with a file and a line
    file: str = "file"
    line: str = "line"
    end: str = "end"
    project: str = "project"
    # node type -> the property naming a file whose whole text is the node's (a file, a module)
    whole: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SourceRange:
    """Where a node's source text is: a file's lines at a revision (empty: the working copy).
    ``last`` 0: to the end of the file."""

    project: str
    file: str
    first: int
    last: int
    revision: str


class SourceText:
    """Text from a file range in a checkout, at the revision the graph was read at.

    ``checkouts`` maps a project (the node's ``project`` property) to its checkout; the key
    ``"*"`` is used for nodes without a project or with one not listed. ``revision(project)``
    says which revision the graph holds (None: unknown, read the working copy instead);
    it is asked once per project.
    """

    def __init__(
        self,
        checkouts: Mapping[str, Path | str],
        revision: Callable[[str], str | None] | None = None,
        fields: SourceFields = SourceFields(),
        run: Callable[..., subprocess.CompletedProcess] | None = None,
    ) -> None:
        self.git = {p: Git(Path(r), run) for p, r in checkouts.items()}
        self._revision = revision or (lambda project: None)
        self._revisions: dict[str, str] = {}
        self.fields = fields

    def _where(self, node: Node) -> tuple[str, int, int] | None:
        """(file, first line, last line) of a node's text; last line 0: to the end."""
        f = self.fields
        whole = dict(f.whole).get(node.type)
        if whole is not None:
            file = node.properties.get(whole)
            return (file, 1, 0) if isinstance(file, str) and file else None
        if f.types and node.type not in f.types:
            return None
        file, line = node.properties.get(f.file), node.properties.get(f.line)
        if not isinstance(file, str) or not file or not isinstance(line, int) or line < 1:
            return None
        end = node.properties.get(f.end)
        return file, line, end if isinstance(end, int) and end >= line else line

    def _git(self, node: Node) -> tuple[str, Git | None]:
        project = str(node.properties.get(self.fields.project) or "")
        return project, self.git.get(project) or self.git.get("*")

    def revision(self, project: str) -> str:
        if project not in self._revisions:
            try:
                self._revisions[project] = self._revision(project) or ""
            except Exception:  # a database that cannot say: read the working copy
                self._revisions[project] = ""
        return self._revisions[project]

    def source(self, node: Node) -> SourceRange | None:
        """Where the node's text is, for a host that shows the file around it; None when it has
        none here."""
        where = self._where(node)
        if where is None:
            return None
        project, _ = self._git(node)
        return SourceRange(project, *where, self.revision(project))

    def state(self, node: Node) -> TextState:
        where = self._where(node)
        if where is None:
            return NONE
        project, git = self._git(node)
        if git is None:
            return TextState(False, f"no checkout set for project {project or '(none)'}")
        rev = self.revision(project)
        if git.lines(rev, where[0]) is None:
            at = f" at {commit_of(rev)}" if rev else ""
            return TextState(False, f"{where[0]} is not in {git.root}{at}")
        return AVAILABLE

    def text(self, node: Node) -> NodeText:
        where = self._where(node)
        if where is None:
            raise TextUnavailable(f"{node.label}: no source text")
        file, line, end = where
        project, git = self._git(node)
        if git is None:
            raise TextUnavailable(f"no checkout set for project {project or '(none)'}")
        rev = self.revision(project)
        lines = git.lines(rev, file)
        if lines is None:
            raise TextUnavailable(f"{file} is not in {git.root}")
        whole = end == 0
        end = min(len(lines), WHOLE_LINES) if whole else min(end, len(lines))
        cut = lines[line - 1 : end]
        at = f" @ {commit_of(rev)}" if rev else " (working copy: may differ from the graph)"
        span = f"{line}-{end}" if end > line else str(line)
        place = f"{file}:{span}{at}"
        if whole:
            more = f", first {end} of {len(lines)} lines" if end < len(lines) else ""
            place = f"{file}{at}{more}"
        return NodeText(
            node.id,
            node.label,
            code_markdown(node.label, cut, line, language_of(file), place),
            len(cut),
            place,
        )


@dataclass(frozen=True)
class TableSpec:
    """Built text from a source's own query: rows for a node, shown as tables.

    ``query`` is the source's (Cypher for Neo4j); it gets the node's key as ``$key`` and returns
    one row per table row with a column per name in ``columns``, plus ``section`` (rows are
    grouped into one table per section, in the order the rows come)."""

    types: frozenset[str]
    title: str
    columns: tuple[str, ...]
    query: str
    note: str = ""  # shown under the table: what it cannot see


Rows = Sequence[Mapping[str, object]]


class TableText:
    """Text for nodes of the specs' types: their rows from the source, as tables.
    ``rows(spec, key)`` runs a spec's query for a node key (e.g. ``Neo4jSource.text_rows``)."""

    def __init__(
        self,
        specs: Iterable[TableSpec],
        rows: Callable[[TableSpec, str], Sequence[Mapping[str, object]]],
    ) -> None:
        self.specs = tuple(specs)
        self.rows = rows

    def _specs(self, node: Node) -> list[TableSpec]:
        return [s for s in self.specs if node.type in s.types]

    def state(self, node: Node) -> TextState:
        return AVAILABLE if self._specs(node) else NONE

    def tables(self, node: Node) -> list[tuple[TableSpec, Rows]]:
        """Each of the node's tables with its rows, as plain data (for tools)."""
        key = node.id.split(":", 1)[1] if ":" in node.id else node.id
        out = []
        for spec in self._specs(node):
            try:
                out.append((spec, self.rows(spec, key)))
            except Exception as exc:  # noqa: BLE001 - said in the reason, not raised as is
                raise TextUnavailable(f"{spec.title}: {type(exc).__name__}: {exc}") from None
        return out

    def markdown(self, node: Node) -> tuple[str, int]:
        """The node's tables as Markdown, and their line count."""
        parts, total = [], 0
        for spec, rows in self.tables(node):
            sections: dict[str, list[list[object]]] = {}
            for r in rows:
                cells = ["" if r.get(c) is None else r.get(c) for c in spec.columns]
                sections.setdefault(str(r.get("section") or ""), []).append(cells)
            md, lines = table_markdown(spec.title, spec.columns, list(sections.items()))
            if not rows:
                md, lines = f"**{spec.title}**\n\nNone.", 3
            if spec.note:
                md, lines = f"{md}\n\n*{' '.join(spec.note.split())}*", lines + 2
            parts.append(md)
            total += lines + 1
        return "\n\n".join(parts), total

    def text(self, node: Node) -> NodeText:
        if not self._specs(node):
            raise TextUnavailable(f"{node.label}: no text")
        tables, _ = self.markdown(node)
        md = f"**{node.label}**  \n`{node.type}`\n\n" + tables
        return NodeText(node.id, node.label, md, len(md.splitlines()), node.type)


class Texts:
    """Several providers: the first that has text for a node gives it."""

    def __init__(self, providers: Iterable[TextProvider]) -> None:
        self.providers = tuple(providers)

    def state(self, node: Node) -> TextState:
        reasons = []
        for p in self.providers:
            s = p.state(node)
            if s.available:
                return s
            if s.reason:
                reasons.append(s.reason)
        return TextState(False, "; ".join(reasons))

    def text(self, node: Node) -> NodeText:
        """The first provider's text; tables of later providers follow it (a function's
        source, then its findings). A table that cannot be read says why, in its place."""
        first = next((p for p in self.providers if p.state(node).available), None)
        if first is None:
            raise TextUnavailable(f"{node.label}: no text")
        out = first.text(node)
        parts = []
        for p in self.providers:
            if p is first or not isinstance(p, TableText) or not p.state(node).available:
                continue
            try:
                parts.append(p.markdown(node)[0])
            except TextUnavailable as exc:
                parts.append(f"*Not read: {cell(str(exc))}*")
        if not parts:
            return out
        md = out.markdown + "\n\n" + "\n\n".join(parts)
        return replace(out, markdown=md, lines=len(md.splitlines()))

    def tables(self, node: Node) -> list[tuple[TableSpec, Rows]]:
        """Every table the providers have for the node, with its rows."""
        return [
            t
            for p in self.providers
            if isinstance(p, TableText) and p.state(node).available
            for t in p.tables(node)
        ]

    def source(self, node: Node) -> SourceRange | None:
        """The source range of the first provider that knows one (``SourceText``)."""
        for p in self.providers:
            found = getattr(p, "source", lambda _node: None)(node)
            if found is not None:
                return found
        return None
