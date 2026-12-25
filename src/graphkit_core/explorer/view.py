"""The Explorer as rows to draw: every text, colour role, button, key and menu, built from the state
and the last readings (brief, sections 1 to 8 and 12). No rule is left to the panel that draws it.

A row is equal to itself while nothing about it changed, so a panel draws again only what did.
Colours are roles of ``graphkit_core.mwidget.design``.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from graphkit_core.explorer import actions, tree
from graphkit_core.explorer import git as g
from graphkit_core.explorer.diff import ref_of
from graphkit_core.explorer.read import (
    BRANCHES,
    CHANGES,
    CONFLICT,
    DELETED,
    DISK,
    FILES,
    FOLDER,
    GONE,
    NESTED,
    RECENT,
    REPO,
    SUBMODULE,
    WORD,
    Branch,
    Commit,
    FileRow,
    operation_text,
    push_off,
)
from graphkit_core.explorer.roots import SWATCHES
from graphkit_core.explorer.state import BUSY, Card, Explorer, branch_words
from graphkit_core.explorer.words import ago, count, short_path, shown, split

ROLE = {"M": "warn", "A": "ok", "U": "ok", "D": "error", "R": "info", "!": "error"}
SHOWN_IN_PUSH = 20
NO_EDITOR = "VS Code's command, code, was not found"
ADD = "+  Add a repo or folder"

# what a row is, for the panel that draws it
LINE, TITLE, BOX, ENTRY, BUTTONS, STRIP = "line", "title", "box", "entry", "buttons", "strip"


@dataclass(frozen=True)
class Act:
    """Something a person can do: ``Explorer.do(what, *args)``."""

    what: str
    args: tuple = ()
    text: str = ""
    tip: str = ""
    on: bool = True
    key: str = ""  # "+", "-", "open", "find"
    main: bool = False  # the button that stands out
    label: str = ""  # its words in a menu, when the button has only a sign
    menu: tuple[Act, ...] = ()  # a submenu
    colour: str = ""  # beside its words in a menu


@dataclass(frozen=True)
class Text:
    text: str
    role: str = "text"
    bold: bool = False
    small: bool = False
    strike: bool = False
    marks: tuple[tuple[int, int], ...] = ()  # characters that matched a search
    fixed: bool = False  # never cut short
    whole: bool = False  # not cut short but left out, when there is no room for it


@dataclass(frozen=True)
class Row:
    key: str
    kind: str = LINE
    left: tuple[Text, ...] = ()
    right: tuple[Text, ...] = ()
    icon: str = ""  # "folder", "src", "tests", "file:py", "branch:on", "branch"
    arrow: bool | None = None  # open, folded, or None for what does not fold
    depth: int = 0
    guides: int = 0  # lines that show the depth
    tip: str = ""
    wrap: bool = False  # its one text takes as many lines as it needs
    click: Act | None = None
    double: Act | None = None
    enter: Act | None = None  # Enter, when it is not the click
    acts: tuple[Act, ...] = ()  # buttons: on a line while it is pointed at or has the focus
    hang: bool = False  # with no arrow: its text stands under the texts of lines that have one
    stay: bool = False  # its buttons are there all the time
    fold: Act | None = None  # the arrow's own act, when a click elsewhere on the line is another
    menu: tuple[Act | None, ...] = ()  # None: a line between
    look: FileRow | None = None  # Space looks inside
    lines: tuple[Text, ...] = ()  # a strip's
    tone: str = "border"  # a strip's border
    value: str = ""  # a box's text
    hint: str = ""
    error: str = ""
    typed: str = ""  # the act a box's text goes to, with the text as its last argument
    submit: Act | None = None
    cancel: Act | None = None


@dataclass(frozen=True)
class CardView:
    root: str
    name: str
    colour: str
    open: bool
    active: bool
    grey: bool
    head: Row
    rows: tuple[Row, ...] = ()


@dataclass(frozen=True)
class View:
    note: str
    cards: tuple[CardView, ...]
    add: Row = field(default_factory=lambda: Row(
        "add", left=(Text(ADD, "text-dim"),), tip="Add a repository or a plain folder",
        click=Act("add"),
    ))  # fmt: skip


def build(ex: Explorer, now: float) -> View:
    names = ex.roots.names()
    cards = []
    for r in ex.roots.items:
        card = ex.cards[r.path]
        is_open = r.path == ex.open
        s = card.status
        cards.append(
            CardView(
                r.path,
                names[r.path],
                r.hex,
                is_open,
                r.path == ex.active,
                s is not None and s.kind == GONE,
                _head(ex, r.path, names[r.path], card, is_open, now),
                tuple(_Body(ex, r.path, card, now).rows()) if is_open else (),
            )
        )
    notes = [ex.problem] if ex.problem else []
    if any(c.status is not None and c.status.no_git for c in ex.cards.values()):
        notes.append(g.WORDS[g.NO_GIT])
    return View(" ".join(notes), tuple(cards))


# ---- a card's own line
def _head(ex: Explorer, root: str, name: str, card: Card, is_open: bool, now: float) -> Row:
    s = card.status
    right: list[Text] = []
    if s is None:
        what = ""
    elif s.kind == GONE:
        what = g.WORDS[g.GONE]
    elif s.kind == FOLDER:
        what = "folder"
    else:
        what = branch_words(s)
        if s.problem is not None:
            right.append(Text("!", "error", bold=True, fixed=True))
        if s.changed:
            right.append(Text(f"● {s.changed}", "warn", fixed=True))
        if s.ahead:
            right.append(Text(f"↑{s.ahead}", "accent-text", fixed=True))
        if s.behind:
            right.append(Text(f"↓{s.behind}", "accent-text", fixed=True))
        if not right:
            last = ago(s.last, now) if s.head else "no commits yet"
            right.append(Text(last, "text-dim", small=True, fixed=True))
    if card.busy:
        right.insert(0, Text(BUSY.get(card.busy[0], "Working…"), "working", small=True, fixed=True))
    at, n = ex.roots.paths.index(root), len(ex.roots.items)
    mine = ex.roots.get(root).colour
    swatches = tuple(
        Act("colour", (root, x), x.capitalize() + (" ✓" if x == mine else ""), colour=x)
        for x in SWATCHES
    )
    toggle = Act("card", (root,), "Fold" if is_open else "Open")
    tip = short_path(root)
    if s is not None and s.kind == REPO and s.last is not None:
        tip += f"\nlast commit {ago(s.last, now)}"
    return Row(
        f"{root}|head",
        left=(
            Text(name, "accent" if root == ex.active else "title", bold=True),
            Text(what, "text-dim"),
        ),
        right=tuple(right),
        arrow=is_open,
        tip=tip,
        click=toggle,
        menu=(
            toggle,
            None,
            Act("up", (root,), "Move up", on=at > 0),
            Act("down", (root,), "Move down", on=at < n - 1),
            Act("", (), "Colour", menu=swatches),
            Act("copy", (root,), "Copy path"),
            None,
            Act("remove", (root,), "Remove from the list"),
        ),
    )


# ---- what an open card holds
class _Body:
    def __init__(self, ex: Explorer, root: str, card: Card, now: float) -> None:
        self.ex, self.root, self.card, self.now = ex, root, card, now
        self.reading = card.reading
        self.s = card.status
        self.out: list[Row] = []

    def key(self, *parts: str) -> str:
        return "|".join((self.root, *parts))

    def say(self, key: str, text: str, role: str = "text-dim", depth: int = 1, **more) -> None:
        left = (Text(text, role, **more),)
        self.out.append(Row(self.key(key), left=left, depth=depth, wrap=True))

    def rows(self) -> list[Row]:
        s, card = self.s, self.card
        path, fetched = short_path(self.root), ()
        if s is not None and s.kind == REPO and s.problem is None:
            fetched = (Text(self.fetched(), "text-dim", small=True, fixed=True),)
        self.out.append(
            Row(
                self.key("fact"),
                left=(Text(path, "text-dim", small=True),),
                right=fetched,
                depth=1,
                tip=path,
            )
        )
        if s is None:
            self.say("wait", "Reading…")
            return self.out
        if s.kind == GONE:
            self.say("gone", f"{g.WORDS[g.GONE]}. The card comes back with the folder.")
            return self.out
        if s.problem is not None:
            self.refusal(s.problem, dismiss=False)
            return self.out
        if self.reading.problem is not None:
            self.refusal(self.reading.problem, "part", dismiss=False)
        if s.kind == REPO:
            self.changes()
        elif card.failure is not None:
            self.refusal(card.failure)
        self.files()
        if s.kind == REPO:
            self.branches()
            self.commits()
        return self.out

    def fetched(self) -> str:
        s = self.s
        if not s.remotes:
            return "no remote"
        if s.fetched is None:
            return "never fetched"
        if s.fetch_failed:
            return f"the last fetch, {ago(s.fetched, self.now)}, brought nothing"
        return f"fetched {ago(s.fetched, self.now)}"

    def part(self, part: str, name: str, fact: str = "", acts: tuple[Act, ...] = ()) -> bool:
        is_open = part in self.card.parts
        self.out.append(
            Row(
                self.key("part", part),
                TITLE,
                left=(Text(name, bold=True), Text(fact, "text-dim")),
                arrow=is_open,
                click=Act("part", (self.root, part), "Fold" if is_open else "Unfold"),
                acts=acts,
                menu=(Act("part", (self.root, part), "Fold" if is_open else "Unfold"), *acts),
            )
        )
        return is_open

    # ---- strips
    def refusal(self, r: g.Refusal, key: str = "failure", dismiss: bool = True) -> None:
        lines = [Text(r.text)]
        if self.card.details:
            files = [Text(f"  {shown(f)}", "text-dim", small=True) for f in r.files[:20]]
            said = [Text(shown(x), "text-dim", small=True) for x in r.details.splitlines()[:40]]
            lines += [*files, *said]
        elif r.files:
            lines += [Text(shown(f), "text-dim", small=True) for f in r.files[:5]]
        buttons = []
        if r.details:
            words = "Hide details" if self.card.details else "Show details"
            buttons.append(Act("details", (self.root,), words))
        if dismiss:
            buttons.append(Act("dismiss", (self.root,), "Dismiss"))
        self.out.append(
            Row(self.key(key), STRIP, lines=tuple(lines), acts=tuple(buttons), tone="error")
        )

    def question(self) -> None:
        p = self.card.ask
        where = f"{shown(p.remote)}/{shown(p.remote_branch)}"
        new = " (new branch there)" if p.new else ""
        lines = [Text(f"{shown(p.branch)}  →  {where}{new}", "accent-text", bold=True)]
        lines += [
            Text(f"{c.id[:7]}  {shown(c.subject)}", small=True) for c in p.commits[:SHOWN_IN_PUSH]
        ]
        if (more := p.count - len(p.commits[:SHOWN_IN_PUSH])) > 0:
            lines.append(Text(f"and {more} more", "text-dim", small=True))
        yes = f"Push {count(p.count, 'commit')}" if p.count else "Push the branch"
        buttons = (
            Act("push-yes", (self.root,), yes, main=True, on=not self.card.busy),
            Act("dismiss", (self.root,), "Cancel"),
        )
        self.out.append(
            Row(self.key("question"), STRIP, lines=tuple(lines), acts=buttons, tone="accent")
        )

    # ---- Changes
    def changes(self) -> None:
        s, card = self.s, self.card
        if not self.part(CHANGES, "Changes", str(s.changed) if s.changed else "none"):
            if card.ask is not None:  # a question or a refusal is not hidden with the list
                self.question()
            if card.failure is not None:
                self.refusal(card.failure)
            return
        if s.operation:
            self.say("operation", operation_text(s), "warn")
        elif s.detached:
            self.say("detached", f"Detached at {s.head[:7]}. Create a branch first to commit.")
        if s.gone:
            self.say("upstream", f"{shown(s.upstream)} is gone", "warn")
        if s.changed:
            self.out.append(
                Row(
                    self.key("message"),
                    BOX,
                    value=card.message,
                    hint="Message (Ctrl+Enter commits)",
                    typed="message",
                    submit=Act("commit", (self.root,)),
                )
            )
        elif s.head:
            when = ago(s.last, self.now)
            self.say("clean", f"Nothing changed since the last commit, {when}.")
        else:
            self.say("clean", "No commits yet, and no files to commit.")
        self.out.append(Row(self.key("git"), BUTTONS, acts=self.git_buttons()))
        if card.busy:
            self.say("busy", BUSY.get(card.busy[0], "Working…"), "working")
        if card.ask is not None:
            self.question()
        if card.failure is not None:
            self.refusal(card.failure)
        self.list("Conflicts", "conflicts", s.conflicts)
        self.list("Staged", "staged", s.staged)
        self.list("Not staged", "changes", s.changes)

    def git_buttons(self) -> tuple[Act, ...]:
        s, card, root = self.s, self.card, self.root
        busy = BUSY.get(card.busy[0], "Working…") if card.busy else ""

        def button(what: str, text: str, why: str, tip: str = "", main: bool = False) -> Act:
            return Act(what, (root,), text, busy or why or tip, not (busy or why), main=main)

        push = push_off(s)
        network = (
            button("fetch", "Fetch", actions.fetch_off(s), "Ask the remote what is new"),
            button("pull", "Pull", actions.pull_off(s), "Fetch, then fast-forward only"),
        )
        if not s.changed:
            text = "Nothing to push"
            if not push:
                text = f"Push {count(s.unpushed, 'commit')}…" if s.unpushed else "Push this branch…"
            return (*network, button("push", text, push, "Shows what would be pushed", main=True))
        why = actions.commit_off(s)
        if not why and not card.message.strip():
            why = "Write a message first"
        n = len(s.staged)
        text = f"Commit {n} staged" if n else "Commit (nothing staged)"
        return (
            button("commit", text, "Stage a file first" if not n else why, "", main=True),
            *network,
            button("push", "Push…", push, "Shows what would be pushed"),
        )

    def list(self, title: str, name: str, rows: Sequence[FileRow]) -> None:
        if not rows:
            return
        acts: tuple[Act, ...] = ()
        off = self.staging_off()
        if name != "conflicts":
            what, sign, word = self.sign(name)
            paths = tuple(r.path for r in rows if r.special != NESTED)
            tip = off or f"{word} all"
            acts = (
                Act(what, (self.root, *paths), f"{sign} all", tip, not off and bool(paths),
                    sign.replace("−", "-"), label=f"{word} all"),
            )  # fmt: skip
        self.out.append(
            Row(
                self.key("list", name),
                left=(
                    Text(title, bold=True, small=True),
                    Text(count(len(rows), "file"), "text-dim", small=True),
                ),
                acts=acts,
                menu=acts,
            )
        )
        limit = self.card.limits.get(f"list:{name}", tree.STEP)
        for r in rows[:limit]:
            self.file(r, name, off=off)
        self.more(len(rows) - limit, f"list:{name}")

    def staging_off(self) -> str:
        if self.card.busy:
            return BUSY.get(self.card.busy[0], "Working…")
        return operation_text(self.s) if self.s.operation else ""

    @staticmethod
    def sign(name: str) -> tuple[str, str, str]:
        return ("unstage", "−", "Unstage") if name == "staged" else ("stage", "+", "Stage")

    def more(self, hidden: int, key: str, depth: int = 1) -> None:
        if hidden > 0:
            act = Act("more", (self.root, key), f"Show {min(hidden, tree.STEP)} more")
            self.out.append(
                Row(self.key("more", key), left=(Text(act.text, "text-dim"),), depth=depth,
                    guides=max(depth - 1, 0), click=act)
            )  # fmt: skip

    # ---- one file, wherever it stands
    def open_act(self, path: str) -> Act:
        why = "" if self.ex.editor else NO_EDITOR
        return Act(
            "open-file", (self.root, path), "↗", why or "Open the file in VS Code", not why, "open",
            label="Open in VS Code",
        )  # fmt: skip

    def file(
        self,
        r: FileRow,
        name: str,
        depth: int = 1,
        guides: int = 0,
        off: str = "",
        left: tuple[Text, ...] | None = None,
        when: float | None = None,
    ) -> None:
        file, folder = split(r.path)
        open_ = self.open_act(r.path)
        inside = r.special in (SUBMODULE, NESTED)
        acts = [] if r.letter == DELETED or inside else [open_]
        if name in ("staged", "changes") and r.special != NESTED:
            what, sign, word = self.sign(name)
            acts.append(
                Act(what, (self.root, r.path), sign, off or word, not off,
                    sign.replace("−", "-"), label=word)
            )  # fmt: skip
        difference = None
        if r.letter and r.letter != CONFLICT and r.special != NESTED:
            difference = Act("diff", (ref_of(r),), "Show what changed")
        click = open_ if r.letter == CONFLICT else difference
        word = r.special or WORD.get(r.letter, "unchanged")
        tip = f"{shown(r.path)}: {word}"
        if r.old_path:
            tip += f"\nwas {shown(r.old_path)}"
        tip += "\nClick: " + (
            "open it in VS Code" if r.letter == CONFLICT else "what changed" if click else "select"
        )
        tip += "  ·  Space: look inside"
        if left is None:
            role = ROLE.get(r.letter, "text")
            left = (
                Text(shown(file), role, strike=r.letter == DELETED),
                Text(shown(folder), "text-dim", small=True),
            )
        when = r.when if when is None else when
        right = [Text(ago(when, self.now), "text-dim", small=True, whole=True)] if when else []
        if r.letter:
            right.append(Text(r.letter, ROLE.get(r.letter, "text"), bold=True, fixed=True))
        menu: list[Act | None] = [difference] if difference is not None else []
        menu += [*acts, None, Act("copy", (self.root, r.path), "Copy path")]
        self.out.append(
            Row(
                self.key(name, r.revision, r.path),
                left=left,
                right=tuple(right),
                icon="folder" if inside else icon_of(file),
                depth=depth,
                guides=guides,
                tip=tip,
                click=click,
                double=open_ if open_ in acts else None,
                enter=None if click else open_,
                acts=tuple(acts),
                menu=tuple(menu),
                look=r,
            )
        )

    def known(self, path: str) -> FileRow:
        """The file as it stands on disk, with its change if there is one."""
        if self._changed is None:
            s = self.s
            self._changed = {r.path: r for r in (*s.staged, *s.changes, *s.conflicts)}
        return self._changed.get(path) or FileRow(self.root, path, DISK)

    _changed: dict[str, FileRow] | None = None

    # ---- Files
    def files(self) -> None:
        card, r = self.card, self.reading
        find = Act(
            "find", (self.root,), "⌕", "Find a file by name, in folded folders too", True, "find",
            label="Find by name",
        )  # fmt: skip
        if not self.part(FILES, "Files", "", (find,)):
            return
        if card.find is not None:
            self.finding()
            return
        if r.tree is None:
            self.say("files-wait", "Reading…")
            return
        rows = tree.rows(r.tree, card.unfolded, card.limits)
        if not rows:
            self.say("files-none", "No files")
        inside = r.files.submodules if r.files is not None else frozenset()
        for t in rows:
            depth = t.depth + 1
            if t.kind == "more":
                self.more(t.hidden, t.path, depth)
            elif t.kind == "folder":
                self.folder(t, depth)
            else:
                f = self.known(t.path)
                if not f.special and t.path in inside:
                    f = replace(f, special=SUBMODULE)
                left = (Text(shown(t.label), ROLE.get(f.letter, "text"),
                             strike=f.letter == DELETED),)  # fmt: skip
                self.file(f, "tree", depth, t.depth, left=left, when=r.times.get(t.path))

    def folder(self, t: tree.TreeRow, depth: int) -> None:
        fact = f"{t.changed} changed" if t.changed else ""
        if not fact and not t.open and t.count is not None:
            fact = count(t.count, "file")
        toggle = Act("folder", (self.root, t.path), "Fold" if t.open else "Unfold")
        base = split(t.path)[0].lower()
        icon = {"src": "src", "tests": "tests", "test": "tests"}.get(base, "folder")
        if t.path.split("/")[0] == "src":
            icon = "src"
        self.out.append(
            Row(
                self.key("folder", t.path),
                left=(
                    Text(shown(t.label), "warn" if t.changed else "text"),
                    Text(fact, "text-dim", small=True),
                ),
                icon=icon,
                arrow=t.open,
                depth=depth,
                guides=t.depth,
                tip=shown(t.path),
                click=toggle,
                menu=(toggle, Act("copy", (self.root, t.path), "Copy path")),
            )
        )

    def finding(self) -> None:
        card, r = self.card, self.reading
        self.out.append(
            Row(
                self.key("find"),
                ENTRY,
                value=card.find,
                hint=f"Find a file in {self.ex.roots.name(self.root)}",
                typed="find-text",
                cancel=Act("find", (self.root,)),
            )
        )
        files = r.walked if self.s.kind == FOLDER else r.files
        if files is None:
            self.say("find-wait", "Reading…")
            return
        found, n = tree.find(files.paths, card.find)
        for f in found:
            name, folder = split(f.path)
            row = self.known(f.path)
            left = (
                Text(shown(name), ROLE.get(row.letter, "text"), strike=row.letter == DELETED,
                     marks=(f.name_mark,) if f.name_mark else ()),
                Text(shown(folder), "text-dim", small=True,
                     marks=(f.folder_mark,) if f.folder_mark else ()),
            )  # fmt: skip
            self.file(row, "found", left=left)
        total = count(len(files.paths), "file")
        text = "Type part of a name; folded folders are searched too"
        if card.find.strip():
            text = f"{n} of {total}" if n <= len(found) else f"{n} of {total}, {len(found)} shown"
        if files.stopped:
            text += ". The search stopped early: this folder holds too much to look through"
        self.say("find-count", text, small=True)

    # ---- Branches
    def branches(self) -> None:
        some = self.reading.branches
        if not self.part(BRANCHES, "Branches", str(len(some)) if some else ""):
            return
        if some is None:
            self.say("branches-wait", "Reading…")
            return
        off = self.staging_off()
        for b in some:
            self.branch(b, off)
        card = self.card
        self.out.append(
            Row(
                self.key("new-branch"),
                left=(Text("+  New branch from here", "text-dim"),),
                depth=1,
                tip=off or "Creates it at the last commit and switches to it",
                click=None if off else Act("new-branch", (self.root,)),
            )
        )
        if card.naming is not None:
            self.out.append(
                Row(
                    self.key("naming"),
                    ENTRY,
                    value=card.naming,
                    hint="Name of the new branch (Enter creates it)",
                    typed="branch-name",
                    submit=Act("create", (self.root,)),
                    cancel=Act("new-branch", (self.root,)),
                    error=card.name_error,
                )
            )

    def branch(self, b: Branch, off: str) -> None:
        if b.worktree:
            fact = f"open in {short_path(b.worktree)}"
        elif not b.upstream:
            fact = "not pushed"
        elif b.gone:
            fact = f"{shown(b.upstream)} is gone"
        else:
            fact = shown(b.upstream)
            counts = [f"{sign}{n}" for sign, n in (("↑", b.ahead), ("↓", b.behind)) if n]
            fact += "  " + " ".join(counts) if counts else ""
        switch = None
        if not b.current and not b.worktree:
            switch = Act("switch", (self.root, b.name), "Switch", off or "Switch to it", not off)
        acts = (switch,) if switch is not None else ()
        self.out.append(
            Row(
                self.key("branch", b.name),
                left=(Text(shown(b.name), bold=b.current),),
                right=(Text(fact, "text-dim", small=True),),
                icon="branch:on" if b.current else "branch",
                depth=1,
                tip=f"{shown(b.name)}: {fact}\nlast commit {ago(b.when, self.now)}",
                enter=switch,
                acts=acts,
                menu=acts,
            )
        )

    # ---- Recent commits
    def commits(self) -> None:
        s, card, some = self.s, self.card, self.reading.commits
        fact = f"{s.unpushed} not pushed" if s.unpushed else ago(s.last, self.now)
        if not self.part(RECENT, "Recent commits", fact):
            return
        if some is None:
            self.say("commits-wait", "Reading…")
            return
        if not some:
            self.say("commits-none", "No commits yet")
        for c in some[: card.commits]:
            self.commit(c)
        if len(some) > card.commits:
            self.out.append(
                Row(
                    self.key("more", RECENT),
                    left=(Text("Show more", "text-dim"),),
                    depth=1,
                    click=Act("more", (self.root, RECENT)),
                )
            )

    def commit(self, c: Commit) -> None:
        is_open = c.id in self.card.commit
        toggle = Act("commit-row", (self.root, c.id), "Fold" if is_open else "Show what it changed")
        waiting = "↑" if c.pushed is False else " "
        self.out.append(
            Row(
                self.key("commit", c.id),
                left=(Text(waiting, "accent-text", fixed=True), Text(shown(c.subject))),
                right=(Text(ago(c.when, self.now), "text-dim", small=True, fixed=True),),
                arrow=is_open,
                depth=1,
                tip=f"{shown(c.subject)}\n{shown(c.author)}",
                click=toggle,
                menu=(toggle,),
            )
        )
        if not is_open:
            return
        files = self.reading.touched.get(c.id)
        key = f"commit:{c.id}"
        if files is None:
            self.out.append(
                Row(self.key(key, "wait"), left=(Text("Reading…", "text-dim"),), depth=2, guides=1)
            )
            return
        pushed = {True: "pushed", False: "not pushed", None: "no remote"}[c.pushed]
        fact = f"{c.id[:7]}  ·  {pushed}  ·  {count(len(files), 'file')}"
        text = (Text(fact, "text-dim", small=True),)
        self.out.append(Row(self.key(key, "fact"), left=text, depth=2, guides=1))
        limit = self.card.limits.get(key, tree.STEP)
        for f in files[:limit]:
            self.file(f, key, depth=2, guides=1)
        self.more(len(files) - limit, key, 2)


def icon_of(name: str) -> str:
    """A file's icon says its type in two letters."""
    ext = os.path.splitext(name)[1].lstrip(".").lower()
    return f"file:{shown(ext[:2])}" if ext else "file:"
