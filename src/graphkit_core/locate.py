"""Locate: which graph node an editor position means, and where a node's text is (no Qt).

An editor has a file and a line; the graph has nodes whose text is a range of a file in a
project's checkout (``node_text.SourceFields``: ``file``, ``line``, ``end``, ``project``, and
``whole`` types such as a file or a module, whose text is a whole file). Two questions:

- **at** a position: the node or nodes whose range holds the line. The rule (``innermost``):
  same file, ``line <= l <= end`` (no ``end``: the one line), only the text-bearing types; the
  narrowest range wins and ties are all kept (a macro that declares five functions on one
  line); a ``whole`` node only when nothing narrower holds the line. No node there: none, never
  the nearest one.
- **source** of a node: its file in the checkout, its lines, and whether the working copy still
  has the graph's text there (``moved``): the graph was read at a revision; the lines may have
  moved since. It says so rather than adjusting them.

The path an editor gives is absolute; it belongs to the checkout that holds it (the deepest, if
checkouts nest) and the project that checkout is for (``source_config`` ``checkouts``; ``"*"``:
any project, the source's default). The candidates come from the source itself
(``Locatable``), opened in the core with the config's own credentials: nothing about the
database goes to the editor.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from graphkit_core.model import Node
from graphkit_core.node_text import Git, SourceFields, commit_of


class Locatable(Protocol):
    """What a source offers for locating (``Neo4jSource`` has it)."""

    @property
    def text_fields(self) -> SourceFields | None: ...

    def nodes_in_file(self, file: str, project: str = "") -> list[Node]: ...

    def node(self, node_id: str) -> Node | None: ...

    def revision(self, project: str = "") -> str | None: ...


# ---- the rule ------------------------------------------------------------------------------
def span(node: Node, fields: SourceFields) -> tuple[int, int] | None:
    """A node's lines (first, last) by the fields; None: it has no range (or is whole)."""
    if dict(fields.whole).get(node.type) is not None:
        return None
    if fields.types and node.type not in fields.types:
        return None
    line = node.properties.get(fields.line)
    if not isinstance(line, int) or isinstance(line, bool) or line < 1:
        return None
    end = node.properties.get(fields.end)
    return line, end if isinstance(end, int) and end >= line else line


def is_whole(node: Node, fields: SourceFields) -> bool:
    return dict(fields.whole).get(node.type) is not None


def innermost(nodes: Iterable[Node], fields: SourceFields, file: str, line: int) -> list[Node]:
    """The nodes a line of ``file`` means: the narrowest ranges holding it (ties: all of them);
    when none holds it, the whole-file nodes naming the file; else none."""
    nodes = list(nodes)
    holding: list[tuple[int, Node]] = []
    for n in nodes:
        s = span(n, fields)
        if s is not None and n.properties.get(fields.file) == file and s[0] <= line <= s[1]:
            holding.append((s[1] - s[0], n))
    if holding:
        width = min(w for w, _ in holding)
        return [n for w, n in holding if w == width]
    whole = dict(fields.whole)
    return [n for n in nodes if n.type in whole and n.properties.get(whole[n.type]) == file]


def checkout_of(path: Path | str, checkouts: Mapping[str, Path]) -> tuple[str, Path, str] | None:
    """(project, checkout, file relative to it) for an absolute path; the deepest checkout
    holding it wins. Project ``""`` for the ``"*"`` checkout (the source's default)."""
    p = Path(path).expanduser().resolve()
    best: tuple[str, Path, str] | None = None
    for project, root in checkouts.items():
        r = Path(root).expanduser().resolve()
        if p.is_relative_to(r) and p != r and (best is None or len(r.parts) > len(best[1].parts)):
            best = ("" if project == "*" else project, r, p.relative_to(r).as_posix())
    return best


# ---- answers -------------------------------------------------------------------------------
@dataclass(frozen=True)
class Found:
    """``locate.at``'s answer before the core shows it."""

    nodes: tuple[Node, ...] = ()
    message: str = ""
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": [{"id": n.id, "label": n.label, "type": n.type} for n in self.nodes],
            "source": self.source,
            "message": self.message,
        }


@dataclass(frozen=True)
class Location:
    """``locate.source``'s answer: where a node's text is in the working copy. ``moved``: the
    working copy's file differs from the graph's revision (True), is the same (False), or that
    cannot be told (None: no revision known, or the revision is not in the checkout)."""

    path: str = ""
    line: int = 0
    end: int = 0  # 0: to the end of the file (a whole-file node)
    revision: str = ""
    moved: bool | None = None
    message: str = ""

    @property
    def found(self) -> bool:
        return bool(self.path)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"message": self.message}
        if self.found:
            out.update(
                path=self.path,
                line=self.line,
                end=self.end,
                revision=self.revision,
                moved=self.moved,
            )
        return out


def moved(git: Git, revision: str, file: str) -> bool | None:
    """Whether ``file`` in the working copy differs from ``revision`` (None: cannot tell)."""
    if not revision or revision.startswith("-"):
        return None
    commit = commit_of(revision)
    if git.ask("rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}") is None:
        return None
    return git.ask("diff", "--quiet", commit, "--", file) is None


# ---- the locator ---------------------------------------------------------------------------
@dataclass
class Place:
    """A source that can locate: its name, its checkouts and how to open it."""

    name: str
    checkouts: Mapping[str, Path]
    open: Callable[[], Any]


class Locator:
    """Answers ``at`` and ``source`` over the configured sources that have checkouts. Each is
    opened when first needed and kept open (``close`` ends them). ``places()`` is asked each
    time, so a changed config is seen."""

    def __init__(
        self,
        places: Callable[[], list[Place]],
        run: Callable[..., subprocess.CompletedProcess] | None = None,
    ) -> None:
        self.places = places
        self._run = run
        self._open: dict[str, Any] = {}

    def close(self) -> None:
        for s in self._open.values():
            closing = getattr(s, "close", None)
            if closing is not None:
                try:
                    closing()
                except Exception:  # noqa: BLE001, S110 - closing a connection that went away
                    pass
        self._open.clear()

    def _source(self, place: Place) -> Any:
        if place.name not in self._open:
            self._open[place.name] = place.open()
        return self._open[place.name]

    def _order(self, places: list[Place], prefer: Iterable[str]) -> list[Place]:
        names = [n for n in prefer if n]
        return sorted(places, key=lambda p: names.index(p.name) if p.name in names else len(names))

    def at(self, path: str, line: int, prefer: Iterable[str] = ()) -> Found:
        """The nodes at ``path``:``line``, from the first source (``prefer``'s first) whose
        checkouts hold the path."""
        places = self._order(self.places(), prefer)
        held = [(p, checkout_of(path, p.checkouts)) for p in places]
        held = [(p, c) for p, c in held if c is not None]
        if not held:
            return Found(message=f"{path} is in no checkout of a source (sources.toml: checkouts)")
        place, (project, _root, file) = held[0]
        try:
            source = self._source(place)
            fields = getattr(source, "text_fields", None)
            if fields is None:
                return Found(
                    message=f"{place.name} says nothing about where text is", source=place.name
                )
            nodes = innermost(source.nodes_in_file(file, project), fields, file, line)
        except Exception as exc:  # noqa: BLE001 - a database that cannot be reached: say so
            return Found(message=f"{place.name}: {type(exc).__name__}: {exc}", source=place.name)
        where = f"{file}:{line}" + (f" ({project})" if project else "")
        if not nodes:
            return Found(message=f"No node at {where} in {place.name}", source=place.name)
        names = ", ".join(n.label for n in nodes[:3]) + (", ..." if len(nodes) > 3 else "")
        return Found(tuple(nodes), f"{len(nodes)} at {where}: {names}", place.name)

    def source(self, node_id: str, prefer: Iterable[str] = ()) -> Location:
        """Where ``node_id``'s text is: the first source (``prefer``'s first) that has the node
        and a checkout for its project."""
        tried = []
        for place in self._order(self.places(), prefer):
            try:
                source = self._source(place)
                fields = getattr(source, "text_fields", None)
                node = source.node(node_id) if fields is not None else None
            except Exception as exc:  # noqa: BLE001 - try the next source, say why at the end
                tried.append(f"{place.name}: {type(exc).__name__}: {exc}")
                continue
            if node is None:
                continue
            return self._location(place, source, fields, node)
        why = f" ({'; '.join(tried)})" if tried else ""
        return Location(message=f"{node_id} is in no source with checkouts{why}")

    def _location(self, place: Place, source: Any, fields: SourceFields, node: Node) -> Location:
        project = str(node.properties.get(fields.project) or "")
        root = place.checkouts.get(project) or place.checkouts.get("*")
        whole = dict(fields.whole).get(node.type)
        s = span(node, fields)
        file = node.properties.get(whole if whole else fields.file)
        if not isinstance(file, str) or not file or (s is None and not whole):
            return Location(message=f"{node.label} has no place in a file")
        if root is None:
            return Location(message=f"no checkout set for project {project or '(none)'}")
        line, end = s if s is not None else (1, 0)
        git = Git(Path(root), self._run)
        if git.path(file) is None:
            return Location(message=f"{file} is not in the working copy of {root}")
        try:
            revision = source.revision(project) or ""
        except Exception:  # noqa: BLE001 - a database that cannot say: unknown
            revision = ""
        changed = moved(git, revision, file)
        lines = f"{line}-{end}" if end > line else (str(line) if end else "whole file")
        note = {
            True: f"; the file changed since the graph was read ({commit_of(revision)}): "
            "the lines may have moved",
            False: "",
            None: "; the graph's revision is not known here: the lines may have moved",
        }[changed]
        return Location(
            str(Path(root).expanduser().resolve() / file),
            line,
            end,
            revision,
            changed,
            f"{node.label}: {file}:{lines}{note}",
        )
