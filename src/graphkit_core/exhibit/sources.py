"""Where a code exhibit's text comes from, and how it stands against other versions of the file.

``Checkouts`` reads a project's files from git at a revision, as the text viewer does
(``node_text.Git``): nothing is fetched, and nothing is written. ``compare`` says whether the same
lines are in another version, ``standing`` puts that in words for the window's origin line.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from graphkit_core.exhibit.comments import CONTEXT, locate
from graphkit_core.exhibit.model import Exhibit, ExhibitError, Origin, Shade, code_exhibit
from graphkit_core.model import Node
from graphkit_core.node_text import Git, SourceRange, commit_of

SAME, MOVED, CHANGED, MISSING = "same", "moved", "changed", "missing"


@dataclass(frozen=True)
class Compared:
    """How an exhibit's own lines (its function's) stand in another version of the file:
    ``same`` place and text, ``moved`` by ``by`` lines, ``changed``, or the file is ``missing``."""

    state: str
    by: int = 0


def compare(exhibit: Exhibit, other: Sequence[str] | None) -> Compared:
    if other is None:
        return Compared(MISSING)
    o = exhibit.origin
    ours = list(exhibit.content[o.first - 1 : o.last])
    if list(other[o.first - 1 : o.last]) == ours:
        return Compared(SAME)
    first, _ = locate(other, o.first, ours)
    return Compared(MOVED, first - o.first) if first else Compared(CHANGED)


def line_there(exhibit: Exhibit, other: Sequence[str], n: int) -> tuple[int, bool]:
    """Line ``n`` in another version: its number there, and whether that is certain (else the
    same number, or the last line)."""
    content = exhibit.content
    seen = compare(exhibit, other)
    if n in exhibit.origin.lines and seen.state in (SAME, MOVED):
        return n + seen.by, True
    before, after = content[max(n - 1 - CONTEXT, 0) : n - 1], content[n : n + CONTEXT]
    first, _ = locate(other, n, content[n - 1 : n], before, after)
    return (first, True) if first else (min(n, max(len(other), 1)), False)


class Checkouts:
    def __init__(
        self,
        roots: Mapping[str, Path | str],
        graph_revision: Callable[[str], str | None] = lambda project: None,
    ) -> None:
        """``roots``: each project's checkout (``"*"``: any other). ``graph_revision(project)``:
        the revision the graph was read at, when that is known."""
        self.git = {project: Git(Path(root)) for project, root in roots.items()}
        self.graph_revision = graph_revision

    def of(self, project: str) -> Git | None:
        return self.git.get(project) or self.git.get("*")

    def open(self, origin: Origin, shades: Sequence[Shade] = ()) -> Exhibit:
        """The exhibit for ``origin`` (its ``last`` 0: to the end of the file). ExhibitError says
        why there is none."""
        git = self.of(origin.project)
        if git is None:
            raise ExhibitError(f"no checkout is set for project {origin.project or '(none)'}")
        lines = git.lines(origin.revision, origin.file)
        if lines is None:
            at = f" at {commit_of(origin.revision)}" if origin.revision else ""
            raise ExhibitError(f"{origin.file} is not in the checkout{at}")
        if not origin.last:
            origin = Origin(**{**vars(origin), "last": max(len(lines), origin.first)})
        return code_exhibit(lines, origin, shades)

    def standing(self, exhibit: Exhibit) -> str:
        """Whether the graph's revision has the same lines, in words ("": it is the graph's)."""
        o = exhibit.origin
        if not o.revision:
            return "the working copy: it may differ from the graph"
        graph = self.graph_revision(o.project) or ""
        if not graph:
            return "the graph's revision is not known"
        there = commit_of(graph)
        if there.startswith(commit_of(o.revision)) or commit_of(o.revision).startswith(there):
            return "the graph's revision"
        git = self.of(o.project)
        seen = compare(exhibit, git.lines(graph, o.file) if git else None)
        if seen.state == SAME:
            return f"the same in the graph's revision, {there}"
        if seen.state == MOVED:
            first, last = o.first + seen.by, o.last + seen.by
            return f"the same in the graph's revision, {there}, but at lines {first} to {last}"
        if seen.state == CHANGED:
            return f"DIFFERENT in the graph's revision, {there}"
        return f"the file is not in the graph's revision, {there}"

    def working_note(self, exhibit: Exhibit) -> str:
        """What to know before opening the working copy ("": it has the same lines)."""
        git = self.of(exhibit.origin.project)
        seen = compare(exhibit, git.working(exhibit.origin.file) if git else None)
        if seen.state == CHANGED:
            return "The working copy, which VS Code opens, is DIFFERENT in these lines."
        if seen.state == MOVED:
            way = "down" if seen.by > 0 else "up"
            return (
                "The working copy, which VS Code opens, has the same lines, "
                f"{abs(seen.by)} further {way}."
            )
        return ""


@dataclass(frozen=True)
class EditorStep:
    """Opening the working copy in an editor: the ``command`` to run (no shell), and ``note``,
    what differs from what is shown. Without a command, ``why`` not."""

    command: tuple[str, ...] = ()
    note: str = ""
    why: str = ""


def find_editor() -> str:
    """VS Code's command, if it is installed."""
    return shutil.which("code") or ""


def editor_step(exhibit: Exhibit, n: int, checkouts: Checkouts, editor: str) -> EditorStep:
    """How to open line ``n`` in VS Code, which shows the working copy."""
    if not editor:
        return EditorStep(why="VS Code's command, code, was not found")
    o = exhibit.origin
    git = checkouts.of(o.project)
    path = git.path(o.file) if git else None
    if path is None:
        return EditorStep(why=f"{o.file} is not in a working copy here")
    there = git.working(o.file) or []
    line, sure = line_there(exhibit, there, n)
    seen = compare(exhibit, there)
    note = ""
    if seen.state == CHANGED:
        note = "The working copy is different from what is shown here."
    if not sure:
        note = f"The working copy is different: line {line} there may be another line."
    elif line != n:
        note = (note + f" Line {n} is line {line} in the working copy.").strip()
    return EditorStep((editor, "--goto", f"{path.resolve()}:{line}"), note)


# ---- from the graph ---------------------------------------------------------------------------
def node_origin(node: Node, where: SourceRange) -> Origin:
    """A graph node's source text as an exhibit's origin. A codegraph node is known by its bare
    ``uid``, as results records name it."""
    uid = node.properties.get("uid")
    return Origin(
        where.file,
        where.first,
        where.last,
        title=str(node.properties.get("qname") or node.label),
        project=where.project,
        revision=where.revision,
        uid=uid if isinstance(uid, str) and uid else node.id,
    )


def node_named(nodes: Iterable[Node], name: str) -> Node:
    """The node an agent or a person means by an id, a ``uid`` or a label; ExhibitError when
    there is none, or more than one."""
    nodes = list(nodes)
    for same in (
        lambda n: n.id == name,
        lambda n: n.properties.get("uid") == name,
        lambda n: name in (n.label, n.properties.get("qname")),
    ):
        found = [n for n in nodes if same(n)]
        if len(found) == 1:
            return found[0]
        if found:
            ids = ", ".join(n.id for n in found[:5])
            raise ExhibitError(f"{len(found)} nodes are called {name!r}: {ids}")
    raise ExhibitError(f"{name!r} is not in the view: show it in the graph first")
