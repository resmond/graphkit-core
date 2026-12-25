"""The Explorer as it stands: which card and parts are open, what is being typed or asked, the last
readings, and what a person's click means (brief, sections 1 to 4, 11 and 12).

``Explorer`` has no thread and no clock of its own. The host

- hands a click to ``do`` and carries out the ``Effect``s it gives back;
- takes the reads that are ``due``, makes them on a thread, and hands each back to ``arrived``;
- hands the end of a write back to ``wrote``;
- draws ``graphkit_core.explorer.view.build(explorer, now)``.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from graphkit_core.explorer import actions, tree
from graphkit_core.explorer import git as g
from graphkit_core.explorer.diff import DiffRef
from graphkit_core.explorer.git import Git, GitError, Refusal
from graphkit_core.explorer.read import (
    BRANCHES,
    CHANGES,
    COMMITS,
    FILES,
    FOLDER,
    RECENT,
    REPO,
    Push,
    Reading,
    Status,
    Want,
)
from graphkit_core.explorer.roots import Roots
from graphkit_core.explorer.schedule import ACTIVATED, Turn
from graphkit_core.explorer.words import shown

PARTS = (CHANGES, FILES, BRANCHES, RECENT)


# ---- what the host is asked to do
@dataclass(frozen=True)
class Effect:
    pass


@dataclass(frozen=True)
class Write(Effect):
    """Run on this repository's own queue; its end goes to ``wrote``."""

    root: str
    what: str  # "commit", "push" ...
    run: Callable[[Git], actions.Done] = field(compare=False)


@dataclass(frozen=True)
class AskPush(Effect):
    """Read what a push would do; the answer goes to ``asked``."""

    root: str


@dataclass(frozen=True)
class ShowDiff(Effect):
    ref: DiffRef


@dataclass(frozen=True)
class OpenFile(Effect):
    path: str


@dataclass(frozen=True)
class Copy(Effect):
    text: str


@dataclass(frozen=True)
class ChooseFolder(Effect):
    pass


@dataclass(frozen=True)
class Save(Effect):
    """The list changed: keep it."""


@dataclass(frozen=True)
class Say(Effect):
    text: str


@dataclass(frozen=True)
class Switched(Effect):
    """Another repository is the active one."""

    root: str


BUSY = {
    "commit": "Committing…", "fetch": "Fetching…", "pull": "Pulling…", "push": "Pushing…",
    "stage": "Staging…", "unstage": "Unstaging…", "switch": "Switching…",
    "create": "Creating a branch…",
}  # fmt: skip


@dataclass
class Card:
    reading: Reading | None = None
    parts: set[str] = field(default_factory=set)
    unfolded: set[str] = field(default_factory=set)  # folders
    limits: dict[str, int] = field(default_factory=dict)  # rows a folder or a list shows
    commits: int = COMMITS
    commit: set[str] = field(default_factory=set)  # unfolded ones
    message: str = ""
    ask: Push | None = None
    asking: bool = False
    failure: Refusal | None = None
    details: bool = False
    naming: str | None = None  # the new branch's name, while its box is open
    name_error: str = ""
    find: str | None = None
    busy: list[str] = field(default_factory=list)
    turn: Turn = field(default_factory=Turn)
    fresh: bool = True  # its parts have not been chosen yet

    @property
    def status(self) -> Status | None:
        return self.reading.status if self.reading is not None else None

    def quiet(self) -> None:
        """Nothing asked, failed, named or looked for."""
        self.ask, self.asking, self.failure, self.details = None, False, None, False
        self.naming, self.name_error, self.find = None, "", None


class Explorer:
    def __init__(self, roots: Roots, problem: str = "", editor: bool = True) -> None:
        self.roots = roots
        self.problem = problem  # said over the list
        self.editor = editor  # VS Code's command was found
        self.cards: dict[str, Card] = {p: Card() for p in roots.paths}
        self.open = roots.active  # the open card's root, "" when it is folded
        self._activated = float("-inf")

    @property
    def active(self) -> str:
        return self.roots.active

    def status(self, root: str) -> Status | None:
        card = self.cards.get(root)
        return card.status if card is not None else None

    # ---- reading ------------------------------------------------------------------------
    def want(self, root: str) -> Want:
        card = self.cards[root]
        if root != self.open:
            return Want(root)
        parts = set(card.parts)
        if card.fresh:  # what it is, is not known yet: read what either kind opens with
            parts |= {CHANGES, FILES} if card.reading is None else set()
        return Want(
            root,
            frozenset(parts),
            card.commits,
            frozenset(card.commit),
            frozenset(card.unfolded),
            tuple(sorted(card.limits.items())),
            card.find is not None,
        )

    def due(self, now: float, timers: bool = True) -> list[tuple[Want, Reading | None]]:
        """The reads to begin now, each with the last reading; they count as begun."""
        out = []
        for root, card in self.cards.items():
            if card.turn.due(now, root == self.open, timers):
                card.turn.begin(now)
                out.append((self.want(root), card.reading))
        return out

    def arrived(self, root: str, reading: Reading | None, now: float) -> bool:
        """A read has ended (None: it was stopped). True when there is something new to draw."""
        card = self.cards.get(root)
        if card is None or not card.turn.end(now) or reading is None:
            return False
        before, card.reading = card.reading, reading
        s = reading.status
        kind = before.status.kind if before is not None else s.kind
        if card.fresh or (kind != s.kind and s.kind in (FOLDER, REPO)):  # it is something else now
            card.fresh = False
            card.parts = {FILES} if s.kind == FOLDER else {CHANGES}
            if FILES in card.parts and reading.tree is None and root == self.open:
                card.turn.asked = True
        if card.ask is not None and (card.ask.branch != s.branch or s.kind != REPO):
            card.ask = None
        return True

    def ask_again(self, *roots: str) -> None:
        for root in roots or tuple(self.cards):
            if root in self.cards:
                self.cards[root].turn.asked = True

    def activated(self, now: float) -> None:
        """The window became active."""
        if now - self._activated >= ACTIVATED:
            self._activated = now
            self.ask_again()

    # ---- writing ------------------------------------------------------------------------
    def writing(self, root: str, what: str) -> None:
        """A write waits or runs, the panel's or an agent's."""
        if (card := self.cards.get(root)) is not None:
            card.busy.append(what)
            card.turn.write_begins()

    def wrote(
        self, root: str, what: str, result: actions.Done | GitError, now: float, ours: bool = True
    ) -> list[Effect]:
        """A write has ended. ``ours``: it was asked for in the panel."""
        failed = result.refusal if isinstance(result, GitError) else None
        if (card := self.cards.get(root)) is None:
            return [Say(failed.text)] if failed is not None else []
        if what in card.busy:
            card.busy.remove(what)
        card.turn.write_ends(now)
        if not ours:
            return []
        if failed is None:
            if what == "commit":
                card.message = ""
            if what == "create":
                card.naming, card.name_error = None, ""
            return [Say(result.text)] if result.text else []
        if failed.kind == g.NAME and card.naming is not None:
            card.name_error = failed.text
        else:
            card.failure, card.details = failed, False
        return []

    def asked(self, root: str, result: Push | GitError) -> None:
        card = self.cards.get(root)
        if card is None or not card.asking:
            return
        card.asking = False
        if isinstance(result, GitError):
            card.failure, card.details = result.refusal, False
        else:
            card.ask = result

    # ---- the list -----------------------------------------------------------------------
    def add(self, path: str, note: str = "") -> list[Effect]:
        """A folder was chosen; ``path`` is already its repository's top folder."""
        path = os.path.realpath(path)
        known = self.roots.get(path) is not None
        self.roots = self.roots.add(path)
        self.cards.setdefault(path, Card())
        out: list[Effect] = [Save()]
        if self.open != path:
            out += self._open(path)
        if known:
            note = f"{self.roots.name(path)} is in the list already"
        return [*out, Say(note)] if note else out

    def _open(self, root: str) -> list[Effect]:
        for card in self.cards.values():
            card.quiet()
        card = self.cards[root]
        was, self.open = self.active, root
        self.roots = self.roots.activate(root)
        if card.status is None or card.status.kind not in (REPO, FOLDER):
            card.fresh, card.parts = True, set()
        else:
            card.parts = {FILES} if card.status.kind == FOLDER else {CHANGES}
        card.commit, card.commits, card.limits = set(), COMMITS, {}
        card.turn.asked = True
        return [Save(), Switched(root)] if was != root else []

    # ---- what a click means -------------------------------------------------------------
    def do(self, what: str, *args) -> list[Effect]:
        """One of the view's ``Act``s."""
        if what in ("refresh", "fold-all", "add"):
            return getattr(self, "_" + what.replace("-", "_"))()
        if what == "diff":
            return [ShowDiff(args[0])]
        root, rest = args[0], args[1:]
        if root not in self.cards:
            return []
        return getattr(self, "_" + what.replace("-", "_"))(root, self.cards[root], *rest) or []

    def _refresh(self) -> list[Effect]:
        self.ask_again()
        return []

    def _fold_all(self) -> list[Effect]:
        if self.open:
            card = self.cards[self.open]
            card.parts, card.find, card.naming = set(), None, None
        return []

    def _add(self) -> list[Effect]:
        return [ChooseFolder()]

    def _card(self, root: str, card: Card) -> list[Effect]:
        if self.open == root:
            self.open = ""
            card.quiet()
            return []
        return self._open(root)

    def _part(self, root: str, card: Card, part: str) -> None:
        card.parts ^= {part}
        if part == FILES and part not in card.parts:
            card.find = None
        card.turn.asked = True

    def _folder(self, root: str, card: Card, path: str) -> None:
        card.unfolded ^= {path}
        card.turn.asked = True

    def _commit_row(self, root: str, card: Card, ident: str) -> None:
        card.commit ^= {ident}
        card.turn.asked = True

    def _more(self, root: str, card: Card, key: str) -> None:
        if key == RECENT:
            card.commits += COMMITS
        else:
            card.limits[key] = card.limits.get(key, tree.STEP) + tree.STEP
        card.turn.asked = True

    def _find(self, root: str, card: Card) -> None:
        if card.find is None:
            card.find = ""
            card.parts |= {FILES}
        else:
            card.find = None
        card.turn.asked = True

    def _find_text(self, root: str, card: Card, text: str) -> None:
        card.find = text

    def _message(self, root: str, card: Card, text: str) -> None:
        card.message = text

    # ---- git
    def _write(
        self, root: str, card: Card, what: str, run: Callable[[Git], actions.Done]
    ) -> list[Effect]:
        if card.busy or card.status is None:
            return []
        card.failure = None
        if what != "push":
            card.ask, card.asking = None, False
        return [Write(root, what, run)]

    def _stage(self, root: str, card: Card, *paths: str) -> list[Effect]:
        return self._write(root, card, "stage", lambda git: actions.stage(git, paths))

    def _unstage(self, root: str, card: Card, *paths: str) -> list[Effect]:
        return self._write(root, card, "unstage", lambda git: actions.unstage(git, paths))

    def _commit(self, root: str, card: Card) -> list[Effect]:
        s, message = card.status, card.message
        if s is None or actions.commit_off(s) or not message.strip():
            return []
        rows = s.staged
        return self._write(root, card, "commit", lambda git: actions.commit(git, message, rows))

    def _fetch(self, root: str, card: Card) -> list[Effect]:
        return self._write(root, card, "fetch", actions.fetch)

    def _pull(self, root: str, card: Card) -> list[Effect]:
        return self._write(root, card, "pull", actions.pull)

    def _push(self, root: str, card: Card) -> list[Effect]:
        if card.busy or card.asking or card.ask is not None:
            return []
        card.failure, card.asking = None, True
        return [AskPush(root)]

    def _push_yes(self, root: str, card: Card) -> list[Effect]:
        plan = card.ask
        if plan is None or card.busy:
            return []
        card.ask = None
        return self._write(root, card, "push", lambda git: actions.push(git, plan))

    def _dismiss(self, root: str, card: Card) -> None:
        card.ask, card.asking, card.failure, card.details = None, False, None, False

    def _details(self, root: str, card: Card) -> None:
        card.details = not card.details

    def _switch(self, root: str, card: Card, branch: str) -> list[Effect]:
        return self._write(root, card, "switch", lambda git: actions.switch(git, branch))

    def _new_branch(self, root: str, card: Card) -> None:
        card.naming, card.name_error = "" if card.naming is None else None, ""

    def _branch_name(self, root: str, card: Card, text: str) -> None:
        card.naming, card.name_error = text, ""

    def _create(self, root: str, card: Card) -> list[Effect]:
        name = (card.naming or "").strip()
        if not name:
            card.name_error = "The branch needs a name"
            return []
        return self._write(root, card, "create", lambda git: actions.create(git, name))

    # ---- files and the list
    def _open_file(self, root: str, card: Card, path: str) -> list[Effect]:
        return [OpenFile(os.path.join(root, path))] if self.editor else []

    def _copy(self, root: str, card: Card, path: str = "") -> list[Effect]:
        return [Copy(shown(os.path.join(root, path) if path else root))]

    def _up(self, root: str, card: Card) -> list[Effect]:
        self.roots = self.roots.move(root, -1)
        return [Save()]

    def _down(self, root: str, card: Card) -> list[Effect]:
        self.roots = self.roots.move(root, 1)
        return [Save()]

    def _colour(self, root: str, card: Card, swatch: str) -> list[Effect]:
        self.roots = self.roots.colour(root, swatch)
        return [Save()]

    def _remove(self, root: str, card: Card) -> list[Effect]:
        name, was = self.roots.name(root), self.active
        self.roots = self.roots.remove(root)
        del self.cards[root]
        if self.open == root:
            self.open = ""
        out: list[Effect] = [Save(), Say(f"{name} left the list. Nothing on disk was changed.")]
        return [*out, Switched(self.active)] if self.active != was else out


def changed_names(s: Status | None) -> Sequence[str]:
    """Each changed file once, for the chat's system text."""
    return [shown(p) for p in sorted(s.letters())] if s is not None else []


def branch_words(s: Status | None) -> str:
    if s is None or s.kind != REPO:
        return ""
    if s.detached:
        return f"detached at {s.head[:7]}"
    return shown(s.branch)


__all__ = ["BUSY", "PARTS", "Card", "Effect", "Explorer", "branch_words", "changed_names"]
