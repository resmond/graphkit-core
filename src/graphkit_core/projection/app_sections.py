"""Two of the Explorer's sections that are the app's own, whatever source is open.

**Journey** lists the journeys (the open one unfolds to its guesses) and, under a heading, the
guide scripts. **Workshop** gathers unfinished work until it has its own place: each line says
what the thing is and where it is heading. The host says what there is now (``JourneyNow``,
``WorkshopPiece``) and answers for a click::

    open-journey <path>    close-journey    open-journey-file      show-guess <name>
    start-script <path>    open-script-file leave-script           resume-script
    prepare-voice          close-script     script-advance <name>
    open-workshop <key>    choose-workshop <key, choice>

Until 2026-12-28 the section was called Frontiers. A host that has not followed yet finds the old
names here, each marked with the brief that takes them away again.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace

from graphkit_core.explorer.view import Act, Row, Text

JOURNEY, WORKSHOP = "journey", "workshop"
ON, OFF = "branch:on", "branch"
OPEN_JOURNEY_FILE = Act("open-journey-file", (), "Open file...", "Open a journey kept elsewhere")
CLOSE_JOURNEY = Act("close-journey", (), "Close", "Close this journey")
OPEN_SCRIPT_FILE = Act(
    "open-script-file", (), "Open file...", "Start a guide script kept elsewhere"
)


@dataclass(frozen=True)
class Choice:
    """One of some: ``key`` goes back to the host."""

    key: str
    label: str
    on: bool = False
    tip: str = ""


@dataclass(frozen=True)
class ScriptNow:
    """The guide script that is open."""

    path: str
    title: str
    running: bool = False
    resume_at: str = ""  # the step it can go on at
    voice: str = ""  # what making its recordings ahead would take ("" none to make)


@dataclass(frozen=True)
class JourneyNow:
    journeys: tuple[Choice, ...] = ()  # by path; the open one is on
    guesses: tuple[Choice, ...] = ()  # the open journey's
    scripts: tuple[Choice, ...] = ()  # by path
    script: ScriptNow | None = None
    advances: tuple[Choice, ...] = ()  # how a script goes from step to step


@dataclass(frozen=True)
class WorkshopPiece:
    """A piece of unfinished work. ``heading``: where it is going, in a few words."""

    key: str
    name: str
    about: str
    heading: str
    shortcut: str = ""
    choices: tuple[Choice, ...] = ()


def leads(now: JourneyNow) -> bool:
    """A guide script is open and not finished: Journey is what one should look at."""
    return now.script is not None and (now.script.running or bool(now.script.resume_at))


def head_row(name: str, title: str, fact: str, about: str, is_open: bool, acts=(), menu=()) -> Row:
    """A section's own line."""
    toggle = Act("unfold", (name,), "Fold" if is_open else "Unfold")
    return Row(
        f"{name}|head",
        left=(Text(title, "title", bold=True), Text(fact, "text-dim")),
        arrow=is_open,
        tip=about,
        click=toggle,
        acts=acts,
        stay=is_open,
        menu=(toggle, None, *menu) if menu else (toggle,),
    )


def journey_rows(now: JourneyNow, unfolded: Collection[str]) -> tuple[Row, tuple[Row, ...]]:
    """The title line and, while it is unfolded, the lines under it."""
    is_open = JOURNEY in unfolded
    journey = next((j for j in now.journeys if j.on), None)
    script = now.script
    fact = ""
    if script is not None and (script.running or script.resume_at):
        fact = f"{script.title}, {'running' if script.running else 'left'}"
    elif journey is not None:
        fact = journey.label
    head = head_row(
        JOURNEY, "Journey", fact, "Journeys through a graph, and guide scripts", is_open,
        (OPEN_JOURNEY_FILE,), (OPEN_JOURNEY_FILE,),
    )  # fmt: skip
    if not is_open:
        return head, ()
    rows: list[Row] = []
    for j in now.journeys:
        rows += _journey(j, now.guesses if j.on else (), unfolded)
    scripts = _scripts(now)
    return head, tuple([*scripts, *rows] if leads(now) else [*rows, *scripts])


def _journey(j: Choice, guesses: tuple[Choice, ...], unfolded: Collection[str]) -> list[Row]:
    name = f"journey:{j.key}"
    is_open = j.on and name in unfolded
    go = Act("open-journey", (j.key,), "Open")
    fold = Act("unfold", (name,), "Fold" if is_open else "Unfold")
    rows = [
        Row(
            f"{JOURNEY}|{j.key}",
            left=(Text(j.label, "accent-text" if j.on else "text"),),
            arrow=is_open if j.on else None,
            hang=not j.on,
            depth=1,
            tip=j.tip,
            click=fold if j.on else go,
            acts=(CLOSE_JOURNEY,) if j.on else (),
            menu=(fold, CLOSE_JOURNEY) if j.on else (go,),
        )
    ]
    for g in guesses if is_open else ():
        show = Act("show-guess", (g.key,), "Show in the graph")
        rows.append(
            Row(
                f"{JOURNEY}|guess:{g.key}",
                left=(Text(g.label, "accent-text" if g.on else "text"),),
                icon=ON if g.on else OFF,
                depth=2,
                tip=g.tip,
                click=show,
                menu=(show,),
            )
        )
    return rows


def _scripts(now: JourneyNow) -> list[Row]:
    ways = tuple(
        Act("script-advance", (a.key,), a.label + (" (now)" if a.on else ""), a.tip, on=not a.on)
        for a in now.advances
    )
    way = next((a.label for a in now.advances if a.on), "")
    rows = [
        Row(
            f"{JOURNEY}|scripts",
            left=(Text("Guide scripts", "title", bold=True), Text(way, "text-dim")),
            depth=1,
            tip="A script leads you through the app step by step; the menu says how it goes on",
            acts=(OPEN_SCRIPT_FILE,),
            menu=(OPEN_SCRIPT_FILE, None, *ways) if ways else (OPEN_SCRIPT_FILE,),
        )
    ]
    s = now.script
    some = list(now.scripts)
    if s is not None and s.path not in {x.key for x in some}:
        some.append(Choice(s.path, s.title))
    for x in some:
        mine = s if s is not None and s.path == x.key else None
        start = Act("start-script", (x.key,), "Start")
        if mine is None:
            rows.append(
                Row(
                    f"{JOURNEY}|script:{x.key}",
                    left=(Text(x.label),),
                    hang=True,
                    depth=1,
                    tip=x.tip,
                    click=start,
                    menu=(start,),
                )
            )
            continue
        close = Act("close-script", (), "Close", "Close this script")
        go: Act = start
        fact, acts = "", (close,)
        if mine.running:
            go = Act("leave-script", (), "Leave", "Leave the script; it can be taken up again")
            fact, acts = "running", (go,)
        elif mine.resume_at:
            go = Act("resume-script", (), "Go on", f"Go on at: {mine.resume_at}")
            fact, acts = f"left at {mine.resume_at}", (go, close)
        voice = (Act("prepare-voice", (), mine.voice),) if mine.voice else ()
        again = () if go is start else (Act("start-script", (x.key,), "Start again"),)
        rows.append(
            Row(
                f"{JOURNEY}|script:{x.key}",
                left=(Text(x.label, "accent-text"), Text(fact, "text-dim")),
                hang=True,
                depth=1,
                tip=mine.title,
                click=None if mine.running else go,
                acts=acts,
                menu=(go, *again, *voice, None, close),
            )
        )
    return rows


def workshop_rows(
    some: Iterable[WorkshopPiece], unfolded: Collection[str], old_names: bool = False
) -> tuple[Row, tuple[Row, ...]]:
    """``old_names``: the acts and the rows' keys as a host that still says Frontiers knows them
    (brief-2026-12-28-frontiers-becomes-workshop; goes with the aliases below)."""
    some = tuple(some)
    is_open = WORKSHOP in unfolded
    keys, noun = (_OLD_KEYS, _OLD_NOUN) if old_names else (WORKSHOP, WORKSHOP)
    head = head_row(
        WORKSHOP, "Workshop", str(len(some)),
        "Unfinished work, on its way to its own place in the app", is_open,
    )  # fmt: skip
    head = replace(head, key=f"{keys}|head")
    if not is_open:
        return head, ()
    rows: list[Row] = []
    for f in some:
        name = f"{WORKSHOP}:{f.key}"
        shown = name in unfolded
        go = Act(f"open-{noun}", (f.key,), "Open")
        fold = Act("unfold", (name,), "Fold" if shown else "Unfold") if f.choices else None
        key = f" ({f.shortcut})" if f.shortcut else ""
        rows.append(
            Row(
                f"{keys}|{f.key}",
                left=(Text(f.name), Text(f.heading, "text-dim")),
                arrow=shown if f.choices else None,
                hang=not f.choices,
                depth=1,
                tip=f"{f.about}{key}\nHeading towards: {f.heading}",
                click=go,
                fold=fold,
                menu=(go, fold) if fold else (go,),
            )
        )
        for c in f.choices if shown else ():
            pick = Act(f"choose-{noun}", (f.key, c.key), "Show")
            rows.append(
                Row(
                    f"{keys}|{f.key}:{c.key}",
                    left=(Text(c.label, "accent-text" if c.on else "text"),),
                    icon=ON if c.on else OFF,
                    depth=2,
                    tip=c.tip,
                    click=pick,
                    menu=(pick,),
                )
            )
    return head, tuple(rows)


# The names of before 2026-12-28, for the hosts that have not followed yet. They go with the last
# step of qt-graphkit-app's brief-2026-12-28-frontiers-becomes-workshop.
FRONTIERS = WORKSHOP  # brief-2026-12-28-frontiers-becomes-workshop
Frontier = WorkshopPiece  # brief-2026-12-28-frontiers-becomes-workshop
frontier_rows = workshop_rows  # brief-2026-12-28-frontiers-becomes-workshop
_OLD_KEYS, _OLD_NOUN = "frontiers", "frontier"  # brief-2026-12-28-frontiers-becomes-workshop


__all__ = [
    "FRONTIERS",
    "JOURNEY",
    "WORKSHOP",
    "Choice",
    "Frontier",
    "JourneyNow",
    "ScriptNow",
    "WorkshopPiece",
    "frontier_rows",
    "head_row",
    "journey_rows",
    "leads",
    "workshop_rows",
]
