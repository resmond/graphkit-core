"""The Explorer's sections under the repositories: Perspectives, Work items, Journey, Workshop.

The first two are the same projections VS Code draws (``PerspectivesPanel``,
``WorkItemsPanel``), as the Explorer's rows (``explorer.view.Row``).
Folded, a section is one line: its name and one fact. What is unfolded
is kept here; ``do`` answers for what only folds, and leaves the rest to the host::

    show-perspective <file, "" for the plain look>     save-view          open-perspective-file
    open-item <id>    open-version <id, ref>           open-material <id, material id>
    new-item          open-job <id>                    edit-file <path>

They follow the open source, not the repository that is active above them, so their lines say
whose they are (``owner``). Journey and Workshop are the app's own, whatever is open: the host
says what there is (``app_sections``), and they are left out until it does.

A section that **leads** is what one should look at now: it comes first, and the host draws it above
everything else in the Explorer, standing out. Today that is Journey, while a guide script is open.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from graphkit_core.explorer.view import Act, Row, Text
from graphkit_core.projection.app_sections import (
    JOURNEY,
    WORKSHOP,
    JourneyNow,
    WorkshopPiece,
    head_row,
    journey_rows,
    leads,
    workshop_rows,
)
from graphkit_core.projection.perspectives import PerspectivesPanel
from graphkit_core.projection.tree import Node
from graphkit_core.projection.work_items import PRIVATE, WorkItemsPanel

PERSPECTIVES, WORK_ITEMS = "perspectives", "work-items"
SECTIONS = (PERSPECTIVES, WORK_ITEMS, JOURNEY, WORKSHOP)
SAVED_AS = {"frontiers": WORKSHOP}  # a section someone left unfolded under the name it had then
PLAIN = "Plain look"
SAVE = Act("save-view", (), "Save this view...", "Keep this view: its look and the nodes shown")
OPEN_FILE = Act("open-perspective-file", (), "Open file...", "Show a perspective kept elsewhere")
NEW = Act("new-item", (), "+", "New work item", key="+", label="New work item...")
ON, OFF = "branch:on", "branch"  # the round mark of the one in use, as a branch has it


def kept_sections(saved: object) -> list[str]:
    """What a host kept of ``open_sections``, read back for ``unfolded``: only sections, and one
    kept under a name it had before is found under today's."""
    names = (
        [SAVED_AS.get(s, s) for s in saved if isinstance(s, str)] if isinstance(saved, list) else ()
    )
    return [s for s in SECTIONS if s in names]


@dataclass(frozen=True)
class SectionView:
    name: str
    head: Row
    rows: tuple[Row, ...] = ()
    leads: bool = False

    @property
    def open(self) -> bool:
        return bool(self.head.arrow)


class Sections:
    """``in_use``: the name of the perspective the graph shows, or None; ``owner``: whose
    perspectives and work items these are ("FreeCAD"). ``journey`` and ``workshop``: what the
    app has of its own now.

    ``frontiers`` is ``workshop`` as a host that has not followed the new name passes it, by name
    or as the seventh argument: its rows keep the acts and keys that host answers to
    (brief-2026-12-28-frontiers-becomes-workshop; it goes with that brief's last step)."""

    def __init__(
        self,
        perspectives: PerspectivesPanel,
        items: WorkItemsPanel,
        in_use: Callable[[], str | None],
        owner: Callable[[], str],
        unfolded: Iterable[str] = (),
        journey: Callable[[], JourneyNow] | None = None,
        frontiers: Callable[[], Iterable[WorkshopPiece]] | None = None,
        *,
        workshop: Callable[[], Iterable[WorkshopPiece]] | None = None,
    ) -> None:
        self.perspectives, self.items = perspectives, items
        self.in_use, self.owner = in_use, owner
        self.journey, self.workshop = journey, workshop or frontiers
        self._old_names = workshop is None and frontiers is not None
        self.unfolded = set(unfolded)  # sections by name, and nodes by id

    def open_sections(self) -> list[str]:
        return [s for s in SECTIONS if s in self.unfolded]

    def do(self, what: str, args: tuple = ()) -> bool:
        """Whether it was only folding, and is done."""
        if what != "unfold":
            return False
        self.unfolded ^= {args[0]}
        return True

    def views(self) -> tuple[SectionView, ...]:
        some = [self._perspectives(), self._work_items()]
        if self.journey is not None:
            now = self.journey()
            some.append(SectionView(JOURNEY, *journey_rows(now, self.unfolded), leads(now)))
        if self.workshop is not None:
            found = tuple(self.workshop())
            rows = workshop_rows(found, self.unfolded, self._old_names)
            some.append(SectionView(WORKSHOP, *rows))
        return tuple(sorted(some, key=lambda s: not s.leads))

    def _head(self, name: str, title: str, fact: str, about: str, acts, menu) -> Row:
        is_open, owner = name in self.unfolded, self.owner()
        said = " · ".join(x for x in (owner, fact) if x)
        if is_open and name == PERSPECTIVES and owner:
            said = owner  # the one in use is marked in the list
        about += f" of {owner}, the open source's repository" if owner else ""
        return head_row(name, title, said, about, is_open, acts, menu)

    # ---- perspectives
    def _perspectives(self) -> SectionView:
        now, nodes = self.in_use(), self.perspectives.tree()
        saved = [n for n in nodes if n.id.startswith("saved:")]
        kept = any(n.label == now and n.state != "problem" for n in saved)
        fact = PLAIN if now is None else now if kept else f"{now} (not saved)"
        head = self._head(
            PERSPECTIVES, "Perspectives", fact, "How the graph is shown: the saved perspectives",
            (SAVE,), (SAVE, OPEN_FILE),
        )  # fmt: skip
        if PERSPECTIVES not in self.unfolded:
            return SectionView(PERSPECTIVES, head)
        rows = [self._look("", PLAIN, now is None, tip="The graph with no perspective")]
        if now is not None and not kept:
            rows.append(
                Row(
                    f"{PERSPECTIVES}|now",
                    left=(Text(now, "accent-text"), Text("not saved", "text-dim")),
                    icon=ON,
                    depth=1,
                    tip="In the graph now; Save this view... keeps it",
                )
            )
        for n in saved:
            file = n.id.partition(":")[2]
            if n.state == "problem":
                rows.append(
                    Row(
                        f"{PERSPECTIVES}|{n.id}",
                        left=(Text(file, "text-dim"), Text("cannot be read", "error")),
                        icon=OFF,
                        depth=1,
                        tip=plain(n.tooltip),
                        menu=(Act("edit-file", (n.open,), "Open its file"),),
                    )
                )
            else:
                tip = plain(n.tooltip)
                rows.append(self._look(file, n.label, n.label == now, n.description, tip, n.open))
        return SectionView(PERSPECTIVES, head, tuple(rows))

    @staticmethod
    def _look(file: str, name: str, on: bool, fact: str = "", tip: str = "", path: str = "") -> Row:
        show = Act("show-perspective", (file,), "Show in the graph")
        return Row(
            f"{PERSPECTIVES}|saved:{file}" if file else f"{PERSPECTIVES}|plain",
            left=(Text(name, "accent-text" if on else "text"), Text(fact, "text-dim")),
            icon=ON if on else OFF,
            depth=1,
            tip=tip,
            click=show,
            menu=(show, Act("edit-file", (path,), "Open its file")) if path else (show,),
        )

    # ---- work items
    def _work_items(self) -> SectionView:
        nodes = self.items.tree()
        n = sum(x.id.startswith("item:") for x in nodes)
        head = self._head(
            WORK_ITEMS, "Work items", str(n) if n else "none", "The work items", (NEW,), (NEW,)
        )
        rows: list[Row] = []
        if WORK_ITEMS in self.unfolded:
            for x in nodes:
                self._node(rows, x, 1)
        return SectionView(WORK_ITEMS, head, tuple(rows))

    def _node(self, rows: list[Row], n: Node, depth: int) -> None:
        folds = n.children is not None or n.lazy
        is_open = n.id in self.unfolded
        fold = Act("unfold", (n.id,), "Fold" if is_open else "Unfold") if folds else None
        kind, _, rest = n.id.partition(":")
        item, _, more = rest.partition(":")
        go: Act | None = None
        acts: tuple[Act, ...] = ()
        if kind == "item":
            go = Act("open-item", (item,), "Open in the Work items panel")
            acts = (Act("open-job", (item,), "Job builder", "This work item's job"),)
        elif kind == "charter":
            go = Act("open-version", (item, ""), "Open in the Work items panel")
        elif kind == "iteration" and n.open:
            go = Act("open-version", (item, more), "Open in the Work items panel")
        elif kind == "material" and n.open:
            go = Act("open-material", (item, more), "Open in the Work items panel")
        role = "error" if n.state == "problem" else "text" if go or folds else "text-dim"
        private = (Text("private", "text-dim", small=True),) if n.decoration == PRIVATE else ()
        menu = [a for a in (go, *acts, fold) if a is not None]
        if n.open and go is not None:
            menu.append(Act("edit-file", (n.open,), "Open its file"))
        rows.append(
            Row(
                f"{WORK_ITEMS}|{n.id}",
                left=(Text(n.label, role), Text(n.description, "text-dim")),
                right=private,
                arrow=is_open if folds else None,
                hang=not folds,
                depth=depth,
                tip=n.label if kind == "item" else "",
                click=go or fold,
                fold=fold,
                acts=acts,
                menu=tuple(menu),
            )
        )
        if folds and is_open:
            children = n.children if n.children is not None else self.items.tree(n.id)
            for x in children:
                self._node(rows, x, depth + 1)


def plain(tooltip: str) -> str:
    """A projection's Markdown tooltip as the words it shows."""
    out, k = [], 0
    while k < len(tooltip):
        k += tooltip[k] == "\\" and k + 1 < len(tooltip)
        out.append(tooltip[k])
        k += 1
    return "".join(out)
