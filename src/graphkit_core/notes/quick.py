"""Quick notes (qt-graphkit D68, no Qt): a few words, spoken or typed, pinned to what is selected
and to what the app was doing.

Like the note a car offers when the driver takes over from the autopilot, a **quick note** is
opened by hand or **offered** by the app when an event matches a rule (an error, a choice set
back at once). A note holds its words, the nodes selected, the parts of the window **picked**
while it was open, a few tags, and its context: what the app was doing (``Activity``), where,
its state, who, when, the source and its revision, and the trigger. Notes go to a ``Queue`` (one
JSON line each) that the design loop reads (``python -m graphkit_core.notes``).

A note is read later, by someone who was not there, so what the app can tell of the moment goes
with it (D85): in ``state`` the names in ``AROUND``, and a **picture** of the window beside the
queue, on this computer only. Where that was not enough, whoever sorts the notes writes what was
missed in ``wanting``; those are what a fuller capture is designed from.
"""

from __future__ import annotations

import getpass
import json
import subprocess
import time
import uuid
from collections import deque
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from graphkit_core.emblems import NODE

TAGS = ("idea", "bug", "confusing", "like")
SUPER = "super"  # the tag of a statement sent from super-notes
AROUND = ("mood", "guide", "work item", "perspective", "panel")  # in ``Note.state``, when known
LAST = 5  # how many of the last things done go with a note
FRESH = 60  # seconds: what was done before that says how long before
PICTURES = "pictures"  # the folder beside the queue


@dataclass
class Activity:
    """The last few things done, newest last, each with its time."""

    keep: int = 8
    items: deque = field(default_factory=deque)

    def did(self, what: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if self.items and self.items[-1][1] == what:  # again, or still at it
            self.items.pop()
        self.items.append((now, what))
        while len(self.items) > self.keep:
            self.items.popleft()

    def recent(self, seconds: float = 60, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now
        return [w for t, w in self.items if now - t <= seconds]

    def last(self, n: int = LAST, now: float | None = None) -> list[str]:
        """The last ``n``, however long ago; what is not fresh says how long before."""
        now = time.time() if now is None else now
        return [
            w if now - t <= FRESH else f"{w} ({round((now - t) / 60)} min before)"
            for t, w in list(self.items)[-n:]
        ]


@dataclass
class Note:
    id: str
    text: str
    nodes: list[str]
    tags: list[str]
    doing: list[str]  # what the app was doing: the last things done
    where: str  # what was open, and what was last touched
    state: dict  # the window's state worth knowing (card states, values, selection)
    who: str
    when: str
    source: str  # the app or draft, and its revision
    trigger: str  # by hand, rule: <name>, super-note
    spoken: bool = False
    status: str = "new"  # new, taken (into the design loop)
    targets: list[str] = field(default_factory=list)  # parts of the window picked
    # the letter each thing had on the screen, for the words that refer to it (``emblems``):
    # letter to thing, a node as "node:<id>"
    letters: dict[str, str] = field(default_factory=dict)
    heard: str = ""  # the words as heard, before any cleaning (to judge the cleaner)
    edited: str = ""  # when it was last changed from its bubble, if ever
    picture: str = ""  # the window as it was, a file on this computer
    wanting: str = ""  # what one had to ask about it later: context it should have had

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Note:
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def make_note(
    text: str,
    *,
    nodes=(),
    tags=(),
    activity: Activity | None = None,
    where: str = "",
    state: dict | None = None,
    source: str = "",
    trigger: str = "by hand",
    spoken: bool = False,
    now: datetime | None = None,
    targets=(),
    heard: str = "",
    letters: Mapping[str, str] | None = None,
) -> Note:
    now = now or datetime.now().astimezone()
    return Note(
        id=uuid.uuid4().hex[:10],
        text=text.strip(),
        nodes=list(nodes),
        tags=list(tags),
        doing=activity.last() if activity else [],
        where=where,
        state=dict(state or {}),
        who=getpass.getuser(),
        when=now.isoformat(timespec="seconds"),
        source=source,
        trigger=trigger,
        spoken=spoken,
        targets=list(targets),
        heard=heard,
        letters=dict(letters or {}),
    )


def amend(old: Note, new: Note) -> Note:
    """A note changed from its bubble: the new words, picks and tags under the old note's id and
    time; the old nodes stay when nothing is selected now, with their letters; spoken if either
    was."""
    letters = dict(new.letters)
    if not new.nodes:
        stay = {at: thing for at, thing in old.letters.items() if thing.startswith(NODE)}
        letters = {**stay, **letters}
    return replace(
        new,
        id=old.id,
        when=old.when,
        nodes=new.nodes or old.nodes,
        letters=letters,
        spoken=old.spoken or new.spoken,
        trigger=old.trigger,
        heard=" / ".join(h for h in (old.heard, new.heard) if h),
        edited=new.when,
        picture=old.picture or new.picture,
        wanting=old.wanting,
    )


def target_name(target: str, titles: dict[str, str]) -> str:
    """ "authoring-tuning/nodes" -> "Tuning › Nodes" (``titles`` maps keys to titles)."""
    parts = [p for p in target.split("/") if p]
    return " › ".join(titles.get(p, p.lstrip("§")) for p in parts)


def revision(folder: Path) -> str:
    """The folder's git revision (short), with a + when it has changes; "" outside git."""
    try:
        rev = subprocess.run(
            ["git", "-C", str(folder), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(folder), "status", "--porcelain", "."],
            capture_output=True,
            text=True,
            timeout=3,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return rev + ("+" if rev and dirty else "")


@dataclass
class Queue:
    """The notes, one JSON line each, for the design loop to read."""

    path: Path

    def add(self, note: Note) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(note)) + "\n")

    def all(self) -> list[Note]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(Note.from_json(json.loads(line)))
            except (ValueError, TypeError):
                continue  # a damaged line is skipped, the rest are read
        return out

    def new(self) -> list[Note]:
        return [n for n in self.all() if n.status == "new"]

    def _write(self, notes: list[Note]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text("".join(json.dumps(asdict(n)) + "\n" for n in notes), encoding="utf-8")
        tmp.replace(self.path)

    def has(self, note_id: str) -> bool:
        return any(n.id == note_id for n in self.all())

    def replace(self, note: Note) -> None:
        """Put ``note`` in place of the note with its id."""
        self._write([note if n.id == note.id else n for n in self.all()])

    def remove(self, note_id: str) -> None:
        """Without it, and without its picture."""
        notes = self.all()
        for n in notes:
            if n.id == note_id and n.picture:
                picture = Path(n.picture)
                if picture.parent == self.path.parent / PICTURES:
                    picture.unlink(missing_ok=True)
        self._write([n for n in notes if n.id != note_id])

    def want(self, note_id: str, what: str) -> bool:
        """Mark a note as wanting context: ``what`` had to be asked. Whether there is such a one."""
        notes = self.all()
        found = [n for n in notes if n.id == note_id]
        for n in found:
            n.wanting = what.strip()
        if found:
            self._write(notes)
        return bool(found)

    def take(self, ids) -> int:
        """Mark notes as taken into the design loop; returns how many were."""
        ids, n = set(ids), 0
        notes = self.all()
        for note in notes:
            if note.id in ids and note.status != "taken":
                note.status = "taken"
                n += 1
        self._write(notes)
        return n


def markdown(notes: list[Note]) -> str:
    """Notes as the design loop reads them."""
    out = []
    for n in notes:
        tags = " ".join(f"#{t}" for t in n.tags)
        head = f"### {n.when} · {n.trigger}"
        head += (" · spoken" if n.spoken else "") + (" · edited" if n.edited else "")
        out.append(
            f"{head} {tags}".rstrip()
            + f"\n\n{n.text or '(no words)'}\n\n"
            + f"- nodes: {', '.join(n.nodes) or '-'}\n"
            + f"- picked: {', '.join(n.targets) or '-'}\n"
            + (
                f"- letters: {', '.join(f'{k} = {v}' for k, v in n.letters.items())}\n"
                if n.letters
                else ""
            )
            + f"- where: {n.where or '-'}\n"
            + f"- doing: {' → '.join(n.doing) or '-'}\n"
            + "".join(f"- {k}: {n.state[k]}\n" for k in AROUND if n.state.get(k))
            + (f"- picture: {n.picture}\n" if n.picture else "")
            + (f"- context wanting: {n.wanting}\n" if n.wanting else "")
            + f"- source: {n.source} · {n.who} · id {n.id} · {n.status}\n"
        )
    return "\n".join(out)


# ---- when the app offers a note by itself ------------------------------------------------------


@dataclass(frozen=True)
class Offer:
    rule: str
    prompt: str
    nodes: tuple[str, ...] = ()
    text: str = ""  # words to start the note with


class Rule:
    name = "rule"

    def seen(self, event: str, data: dict, now: float) -> Offer | None:
        raise NotImplementedError


class Reversal(Rule):
    """A choice set back within ``within`` seconds: like taking over from the autopilot, a moment
    worth a note. Event "option": data key, old, new (and title)."""

    name = "undone at once"

    def __init__(self, within: float = 5.0) -> None:
        self.within = within
        self.last: dict[str, tuple[float, object, object]] = {}  # key -> (when, from, to)

    def seen(self, event: str, data: dict, now: float) -> Offer | None:
        if event != "option":
            return None
        key, old, new = data["key"], data["old"], data["new"]
        prev = self.last.get(key)
        self.last[key] = (now, old, new)
        if prev and now - prev[0] <= self.within and prev[1] == new:
            self.last.pop(key)
            title = data.get("title", key)
            return Offer(
                self.name,
                f"You set {title} back at once - say why?",
                text=f"{title}: tried {old}, went back to {new}. ",
            )
        return None


class Failure(Rule):
    """Something went wrong inside the app. Event "error": data error."""

    name = "error"

    def seen(self, event: str, data: dict, now: float) -> Offer | None:
        if event != "error":
            return None
        return Offer(
            self.name,
            "Something went wrong - a note while it is fresh?",
            text=f"[{data.get('error', 'error')}] ",
        )


def offered(rules: list[Rule], event: str, data: dict, now: float | None = None) -> Offer | None:
    """The first offer any rule makes for this event."""
    now = time.time() if now is None else now
    for rule in rules:
        offer = rule.seen(event, data, now)
        if offer:
            return offer
    return None
