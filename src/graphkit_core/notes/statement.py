"""A statement assembled as a tree of points, by rules alone (super-notes, qt-graphkit D68, no Qt).

Spoken or typed words come in. A sentence that is only a **command** ("tab", "untab", "next
point", "go to start", "go to end") is taken out by rule and changes the structure; the rest
become **points** at the **cursor**. Before sending, ``check`` looks for what is likely wrong.
What a rule cannot decide is an **exception**: the point is flagged, the person settles it, and
the exception is logged (``Exceptions``), so that a kind that keeps coming can become a rule
(tool-making mode: the AI is not in the loop).

Several points can be worked on at once (the owner, 2026-12-18): ``indent_many``,
``outdent_many``, ``delete_many`` and ``move_many`` take the ids of a selection.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# what is said (lower case, no punctuation) -> the command
COMMANDS = {
    "tab": "tab",
    "indent": "tab",
    "untab": "untab",
    "un tab": "untab",
    "on tab": "untab",
    "outdent": "untab",
    "next point": "next",
    "next": "next",
    "new point": "next",
    "bullet": "next",
    "go to start": "start",
    "back to the start": "start",
    "rewind": "start",
    "go to end": "end",
    "go to the end": "end",
}
# starting a longer sentence, these are flagged: maybe meant as a command
STRONG = ("un tab", "outdent", "indent", "untab", "tab")
SENTENCE = re.compile(r"[^.!?;]+[.!?;]*")
LONG = 60  # words: a point longer than this may be two


def bare(text: str) -> str:
    """Lower case, without punctuation: how a sentence is compared with the commands."""
    return re.sub(r"[^\w\s]", "", text).strip().lower()


@dataclass(frozen=True)
class Op:
    kind: str  # "text" or a command
    text: str = ""
    flag: str = ""  # why a rule could not decide (an exception), if so


def parse(words: str) -> list[Op]:
    """Words, as heard or typed, into ops: a sentence that is only a command phrase is that
    command; a sentence that starts with a strong command word followed by more words stays text,
    flagged; the text between two commands is one point."""
    ops: list[Op] = []
    buf: list[str] = []
    flag = ""

    def flush() -> None:
        nonlocal flag
        text = " ".join(s.strip() for s in buf if s.strip()).strip()
        if text:
            ops.append(Op("text", text, flag))
        buf.clear()
        flag = ""

    for sentence in SENTENCE.findall(words):
        b = bare(sentence)
        if not b:
            continue
        if b in COMMANDS:
            flush()
            ops.append(Op(COMMANDS[b]))
            continue
        first = next((w for w in STRONG if b.startswith(w + " ")), None)
        if first:
            flag = f'starts with "{first}" - meant as a command?'
        buf.append(sentence)
    flush()
    return ops


@dataclass
class Point:
    text: str
    depth: int = 0
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    spoken: bool = False
    flag: str = ""  # an exception the person has not settled yet
    targets: list[str] = field(default_factory=list)


@dataclass
class Statement:
    """Points in order, and a cursor: a new point goes in after ``at`` (-1: before the first).
    ``depth`` is the depth the next point gets. No point is more than one deeper than the point
    before it."""

    points: list[Point] = field(default_factory=list)
    at: int = -1
    depth: int = 0

    # ---- the cursor
    def current(self) -> Point | None:
        return self.points[self.at] if 0 <= self.at < len(self.points) else None

    def put(self, at: int) -> None:
        self.at = max(-1, min(at, len(self.points) - 1))
        cur = self.current()
        self.depth = cur.depth if cur else 0

    def to_start(self) -> None:
        self.put(-1)

    def to_end(self) -> None:
        self.put(len(self.points) - 1)

    def _most_depth(self) -> int:
        cur = self.current()
        return cur.depth + 1 if cur else 0

    def index(self, point_id: str) -> int:
        return next((i for i, p in enumerate(self.points) if p.id == point_id), -1)

    # ---- one point
    def add(self, text: str, spoken: bool = False, flag: str = "") -> Point:
        p = Point(
            text=text.strip(),
            depth=min(self.depth, self._most_depth()),
            spoken=spoken,
            flag=flag,
        )
        self.points.insert(self.at + 1, p)
        self.at += 1
        self._settle()
        return p

    def tab(self) -> None:
        """The next point one deeper (at most one under the point before it)."""
        self.depth = min(self.depth + 1, self._most_depth())

    def untab(self) -> None:
        self.depth = max(0, self.depth - 1)

    def indent(self, i: int | None = None) -> None:
        """The point itself one deeper (Tab on a point)."""
        i = self.at if i is None else i
        if 0 <= i < len(self.points):
            self.indent_many([self.points[i].id])

    def outdent(self, i: int | None = None) -> None:
        i = self.at if i is None else i
        if 0 <= i < len(self.points):
            self.outdent_many([self.points[i].id])

    def delete(self, i: int | None = None) -> None:
        i = self.at if i is None else i
        if 0 <= i < len(self.points):
            self.delete_many([self.points[i].id])

    def move(self, i: int, j: int) -> None:
        """Move point i to place j (a drag, or Alt+Up/Down); the cursor goes with it."""
        if 0 <= i < len(self.points) and 0 <= j < len(self.points) and i != j:
            p = self.points.pop(i)
            self.points.insert(j, p)
            self.at = j
            self._settle()

    def order(self, ids: list[str], cursor_after: str | None) -> None:
        """A new order from the view (after a drag): ids in order, and the point the cursor row
        sits after (None: at the start)."""
        by_id = {p.id: p for p in self.points}
        self.points = [by_id[i] for i in ids if i in by_id] + [
            p for p in self.points if p.id not in ids
        ]
        self.at = self.index(cursor_after) if cursor_after else -1
        self._settle()

    def edit(self, i: int, text: str) -> None:
        """New words for a point (the box a click opens)."""
        if 0 <= i < len(self.points) and text.strip():
            self.points[i].text = text.strip()

    def settle_flag(self, i: int) -> None:
        if 0 <= i < len(self.points):
            self.points[i].flag = ""

    # ---- several points at once (a selection, by ids)
    def _picked(self, ids: Iterable[str]) -> list[int]:
        wanted = set(ids)
        return [i for i, p in enumerate(self.points) if p.id in wanted]

    def runs(self, ids: Iterable[str]) -> list[list[int]]:
        """The selected points as runs of neighbours, in order."""
        out: list[list[int]] = []
        for i in self._picked(ids):
            if out and out[-1][-1] == i - 1:
                out[-1].append(i)
            else:
                out.append([i])
        return out

    def indent_many(self, ids: Iterable[str]) -> bool:
        """Each run of selected points one deeper, together, where its first point can go one
        deeper (not deeper than one under the point before the run). True if anything moved."""
        moved = False
        for run in self.runs(ids):
            first = run[0]
            if first == 0 or self.points[first].depth > self.points[first - 1].depth:
                continue
            for i in run:
                self.points[i].depth += 1
            moved = True
        if moved:
            self._settle()
            cur = self.current()
            self.depth = cur.depth if cur else self.depth
        return moved

    def outdent_many(self, ids: Iterable[str]) -> bool:
        """Each selected point one shallower (those at the top stay). True if anything moved."""
        moved = False
        for i in self._picked(ids):
            if self.points[i].depth > 0:
                self.points[i].depth -= 1
                moved = True
        if moved:
            self._settle()
            cur = self.current()
            self.depth = cur.depth if cur else self.depth
        return moved

    def delete_many(self, ids: Iterable[str]) -> int:
        """Delete the selected points; the cursor goes to the point before the first of them.
        Returns how many went."""
        picked = self._picked(ids)
        if not picked:
            return 0
        cursor_id = self.current().id if self.current() else None
        gone = {self.points[i].id for i in picked}
        before = picked[0] - 1
        keep_after = self.points[before].id if before >= 0 else None
        self.points = [p for p in self.points if p.id not in gone]
        if cursor_id is not None and cursor_id not in gone:
            self.put(self.index(cursor_id))
        else:
            self.put(self.index(keep_after) if keep_after else (0 if self.points else -1))
        self._settle()
        return len(gone)

    def move_many(self, ids: Iterable[str], to: int) -> bool:
        """Move the selected points, in their order, so the first of them stands at ``to`` among
        the points that are not moved (a drag of a selection, or Alt+Up/Down); the cursor goes to
        the last moved point."""
        picked = self._picked(ids)
        if not picked:
            return False
        moving = [self.points[i] for i in picked]
        rest = [p for p in self.points if p not in moving]
        to = max(0, min(to, len(rest)))
        new = rest[:to] + moving + rest[to:]
        if [p.id for p in new] == [p.id for p in self.points]:
            return False
        self.points = new
        self.at = self.index(moving[-1].id)
        self._settle()
        return True

    def shift_many(self, ids: Iterable[str], by: int) -> bool:
        """Alt+Up / Alt+Down on a selection: one place up or down."""
        picked = self._picked(ids)
        if not picked:
            return False
        return self.move_many(ids, max(0, picked[0] + by))

    def _settle(self) -> None:
        """No point deeper than one under the one before it (after a move or a delete)."""
        prev = -1
        for p in self.points:
            p.depth = max(0, min(p.depth, prev + 1))
            prev = p.depth

    # ---- words in
    def take(self, words: str, spoken: bool = False) -> list[Op]:
        """Apply what was said or typed; returns the ops, so the caller can log flagged ones."""
        return self.apply(parse(words), spoken)

    def apply(self, ops: list[Op], spoken: bool = False) -> list[Op]:
        for op in ops:
            if op.kind == "text":
                self.add(op.text, spoken=spoken, flag=op.flag)
            elif op.kind == "tab":
                self.tab()
            elif op.kind == "untab":
                self.untab()
            elif op.kind == "start":
                self.to_start()
            elif op.kind == "end":
                self.to_end()
            # "next": the texts before and after it are points already
        return ops

    def settle_as(self, i: int, how: str) -> str:
        """The person settles a flagged point: "text" keeps it; "command" takes its first word as
        the command it was meant to be and applies it to the point. Returns the flag settled."""
        if not 0 <= i < len(self.points):
            return ""
        p = self.points[i]
        flag = p.flag
        if how == "command":
            words = p.text.split(None, 1)
            command = COMMANDS.get(bare(words[0]) if words else "", "tab")
            rest = words[1].lstrip(" ,.;:") if len(words) > 1 else ""
            p.text = rest[:1].upper() + rest[1:]
            if command == "tab":
                self.indent(i)
            elif command == "untab":
                self.outdent(i)
        self.settle_flag(i)
        return flag

    # ---- out
    def labels(self) -> list[str]:
        """Each point's number as it will be sent (1. a. i. -)."""
        out, counts = [], []
        for p in self.points:
            counts = counts[: p.depth + 1]
            while len(counts) <= p.depth:
                counts.append(0)
            counts[p.depth] += 1
            out.append(label(p.depth, counts[p.depth]))
        return out

    def markdown(self) -> str:
        """Numbered as the owner writes by hand: 1. at the top, a. under it, i. under that,
        then -."""
        return "\n".join(
            "   " * p.depth + f"{n} {p.text}"
            for p, n in zip(self.points, self.labels(), strict=True)
        )

    def to_json(self) -> dict[str, Any]:
        return {"points": [asdict(p) for p in self.points], "at": self.at, "depth": self.depth}

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Statement:
        return cls(
            points=[Point(**p) for p in d.get("points", [])],
            at=d.get("at", -1),
            depth=d.get("depth", 0),
        )


def label(depth: int, n: int) -> str:
    if depth == 0:
        return f"{n}."
    if depth == 1:
        return f"{_letters(n)}."
    if depth == 2:
        return f"{_roman(n)}."
    return "-"


def _letters(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


def _roman(n: int) -> str:
    out = ""
    for v, r in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out, n = out + r, n - v
    return out


@dataclass
class Undo:
    """Snapshots of the statement: ``seen`` after every change; ``undo`` and ``redo`` give the
    one to show."""

    back: list[dict] = field(default_factory=list)
    ahead: list[dict] = field(default_factory=list)
    last: dict | None = None
    most: int = 200

    def seen(self, snap: dict) -> None:
        if self.last is not None and snap != self.last:
            self.back = (self.back + [self.last])[-self.most :]
            self.ahead.clear()
        self.last = snap

    def undo(self) -> dict | None:
        if not self.back:
            return None
        self.ahead.append(self.last)
        self.last = self.back.pop()
        return self.last

    def redo(self) -> dict | None:
        if not self.ahead:
            return None
        self.back.append(self.last)
        self.last = self.ahead.pop()
        return self.last


@dataclass(frozen=True)
class Finding:
    kind: str
    point: int  # index, -1 for the whole statement
    text: str


def check(s: Statement) -> list[Finding]:
    """What is likely wrong, by rule: nothing to send, empty points, a sentence said twice (the
    recogniser hears again), a point still flagged, a very long point that may be two."""
    if not s.points:
        return [Finding("empty", -1, "nothing to send yet")]
    out: list[Finding] = []
    seen: dict[str, int] = {}
    for i, p in enumerate(s.points):
        if not p.text.strip():
            out.append(Finding("empty point", i, "an empty point"))
        if p.flag:
            out.append(Finding("flagged", i, p.flag))
        for sent in SENTENCE.findall(p.text):
            b = bare(sent)
            if len(b.split()) >= 4:
                if b in seen:
                    out.append(Finding("repeated", i, f'said twice: "{sent.strip()[:50]}"'))
                seen.setdefault(b, i)
        if len(p.text.split()) > LONG:
            out.append(Finding("long", i, "a long point - maybe two?"))
    return out


@dataclass
class Exceptions:
    """Each time a rule could not decide, a line: what, the words, and later how the person
    settled it (JSON lines)."""

    path: Path

    def log(self, kind: str, detail: str, words: str = "") -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = {
            "when": datetime.now().astimezone().isoformat(timespec="seconds"),
            "kind": kind,
            "detail": detail,
            "words": words,
            "ai": "exception",
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def all(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out


def kinds(exceptions: list[dict]) -> dict[str, int]:
    """How often each kind came up: a kind that keeps coming is the next rule to write."""
    out: dict[str, int] = {}
    for e in exceptions:
        out[e["kind"]] = out.get(e["kind"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))
