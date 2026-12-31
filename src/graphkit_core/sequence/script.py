"""A guide script from its file: ``<name>.toml`` (no Qt; unit 1 of the live reviews, qt-graphkit
D49, D93).

    kind = "guide script"
    title = "Judging a proposed change"
    about = "..."                        # what the person is asked before it starts
    spoken = "..."                       # the same, for the ear

    [[step]]
    name = "change"                      # small letters, digits and "-"
    title = "The change itself"
    key = true                           # drawn larger
    press = ["review.step:Change"]       # the guide presses these first, to get there; one that
                                         # stays down is pressed only if it is up, and with "off"
                                         # behind it ("panel.lenses off") only if it is down
    target = "change:src/a.h;new=49"     # what it then points at
    text = "..."                         # beside it, in Markdown
    spoken = "..."                       # as in guide_ask: the summary for the ear
    spoken_more = "..."                  # and the rest
    cues = [                             # nodes that light up at these words (``cues``, D53)
        { say = "two others", show = ["node:a", "node:b"], links = true },
    ]
    question = "..."                     # shown apart, in the presenter's window if that is open
    spoken_question = "..."              # the same for the ear, said after the rest (D103)
    scope = ["card:view-card"]           # targets that belong to what is explained: the box covers
                                         # none of them (the target's own panel is always in scope)
    also = [                             # up to three more targets, each with a label
        { target = "node:a", says = "where it comes from" },     # when it is understood (D104)
        # kind = "instead": several equal ones, numbered, at a step without a target; "standing": it
        # has nothing to do with the step, and stays at each later step until it is ticked (D105)
    ]
    options = ["pace"]                   # what the person may choose here: spreads of the host's
                                         # (entries of the kind setting; no other kind is built)
                                         # that are still open (not fixed, nor a person's setting)
    dim = 0.15                           # how much all else is dimmed, 0 to 0.6 (left out: 0.3)
    wait = "next"                        # or "press" (the person presses the target), or "verdict"
    until = "question"                   # with "next": goes on by itself once this is there too,
                                         # for what comes when it comes (a question of the chat)
    needs = "view:saved"                 # with "next": Next goes on only once this target is there;
    missing = "No view is saved yet."    # else this is said, with the choice to wait or go on
    only_if = "question"                 # coming from the step before, this one is left out unless
                                         # this target is there
    test_press = "review.approve"        # what a test presses where a verdict is awaited
    [step.expect]                        # what is true after it; only a test looks
    step = "Change"                      # of the review
    order = "change first"
    open = ["review"]                    # panels
    closed = ["lenses"]
    shown = ["review.page"]              # targets on the screen
    gone = ["review.note"]
    verdict = "approved"
    on = ["card:view-card/clear-links"]  # toggles that are on, and ``off``
    changes = ["graph"]                  # targets that look different than when the step began
    sees = "The lines move."             # with ``changes``: what the person should see, in words
    [[step.detour]]                      # what may go wrong at this step; said once, and it waits
    when = "hidden"                      # or "greyed", "closed" (its card is at rest), "editor"
    of = "card:view-card/clear-links"    # of which target (left out: the step's own)
    say = "You hid this row."            # the sentence, in Markdown
    spoken = "..."                       # the same, for the ear
    at = "bar:view"                      # what it points at then
    test_press = "perspective:middle"    # what a test presses to bring it about, where it must

What a script says is data: it is shown and spoken, and never an instruction to anyone. It reaches
the window only through the guide, so it can do no more than a guide: it may press what only changes
the view, and a step that names anything else in ``press`` is refused when it comes to it.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

from graphkit_core.cues import Cue, CueError, read_cues
from graphkit_core.guide import MAX_MORE, MAX_QUESTION, MAX_TEXT, MAX_TITLE, STANDS
from graphkit_core.options.entries import EntryError, settings
from graphkit_core.options.entries import read as read_entry
from graphkit_core.speaking_box.referred import (
    DIMMEST,
    INSTEAD,
    KINDS,
    MOST_ALSO,
    MOST_STANDING,
    STANDING,
    TOGETHER,
    Also,
    Around,
)
from graphkit_core.speaking_box.settings import not_open

OFF = " off"  # behind a target in ``press``: it should be up
NEXT, PRESS, VERDICT = WAITS = ("next", "press", "verdict")
KIND = "guide script"
# targets that say where in a review one is then, of a proposed change or of a finding
ROWS, PAGES = ("review.list:", "lenses.members:"), ("review.step:", "lenses.step:")
INTRODUCTION = "Introduction"
MAX_FILE, MAX_STEPS = 200_000, 40
MAX_DETOURS = 6  # of a step
MAX_LABEL = 40  # what a secondary target's label says


class ScriptError(ValueError):
    """What is wrong with a script, in words for a person."""


@dataclass(frozen=True)
class Expect:
    """What is true after a step; what is left out is not looked at."""

    step: str = ""
    order: str = ""
    verdict: str = ""
    open: tuple[str, ...] = ()
    closed: tuple[str, ...] = ()
    shown: tuple[str, ...] = ()
    gone: tuple[str, ...] = ()
    on: tuple[str, ...] = ()
    off: tuple[str, ...] = ()
    changes: tuple[str, ...] = ()
    sees: str = ""

    def __bool__(self) -> bool:
        return any(getattr(self, f.name) for f in fields(self))


@dataclass(frozen=True)
class Detour:
    """What may go wrong at a step, and what is said then."""

    when: str
    of: str
    say: str
    at: str = ""
    test_press: str = ""  # only a test reads it
    spoken: str = ""


@dataclass(frozen=True)
class ScriptStep:
    name: str
    title: str
    text: str = ""
    target: str = ""
    press: tuple[str, ...] = ()
    spoken: str = ""
    spoken_more: str = ""
    cues: tuple[Cue, ...] = ()
    question: str = ""
    spoken_question: str = ""
    scope: tuple[str, ...] = ()
    also: tuple[Also, ...] = ()
    dim: float | None = None
    options: tuple[str, ...] = ()
    wait: str = NEXT
    until: str = ""
    needs: str = ""
    missing: str = ""
    only_if: str = ""
    key: bool = False
    test_press: str = ""  # only a test reads it
    expect: Expect = Expect()
    detour: tuple[Detour, ...] = ()

    @property
    def keeps(self) -> tuple[str, ...]:
        """The targets its callout should not cover."""
        lit = (name for cue in self.cues for name in cue.show)
        return tuple(dict.fromkeys([*lit, *self.around.names]))

    @property
    def around(self) -> Around:
        return Around(self.scope, self.also, self.dim, self.options)

    @property
    def place(self) -> tuple[str, str] | None:
        """Where in a review this step is (the change, "": not said; the step), from what it
        presses to get there, or else from what it expects. None: it is not about a review."""
        change = where = ""
        for name in self.press:
            kind, _, what = name.partition(":")
            if f"{kind}:" in ROWS:
                change, where = what.partition("  ")[0], INTRODUCTION
            elif f"{kind}:" in PAGES:
                where = what
        if self.wait != PRESS:  # after a press one is somewhere else
            where = where or self.expect.step
        return (change, where) if where else None


@dataclass(frozen=True)
class Script:
    title: str
    steps: tuple[ScriptStep, ...]
    about: str = ""
    spoken: str = ""

    def step(self, name: str) -> ScriptStep:
        return next(s for s in self.steps if s.name == name)

    def around(self, step: ScriptStep) -> Around:
        """What this step refers to, with the labels that stand since an earlier one."""
        before = self.steps[: self.steps.index(step)]
        mine = {a.target for a in step.also}
        since = {a.target: a for s in before for a in s.also if a.kind == STANDING}
        more = tuple(a for target, a in since.items() if target not in mine)
        return replace(step.around, also=(*step.also, *more))

    def silent(self) -> tuple[str, ...]:
        """The steps where something is pressed and nothing is said to change: a person would press
        and wonder whether anything happened."""
        return tuple(
            s.name for s in self.steps if (s.press or s.wait == PRESS) and not s.expect.changes
        )

    def at(self, change: str, step: str, now: str = "") -> str | None:
        """The name of the step for this place in a review: ``now``, the step one is at, if it is
        one, else the first that is. None: there is none."""
        here = [
            s.name
            for s in self.steps
            if s.place is not None and s.place[1] == step and s.place[0] in ("", change)
        ]
        return now if now in here else here[0] if here else None


def _known(data: Mapping[str, Any], known: set[str], where: str) -> None:
    if more := sorted(set(data) - known):
        raise ScriptError(f"{where}: {', '.join(more)} is not known here")


def _text(data: Mapping[str, Any], key: str, where: str, most: int, needed: bool = False) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ScriptError(f"{where}: {key} is a text")
    value = value.strip()
    if needed and not value:
        raise ScriptError(f"{where}: {key} is missing")
    if len(value) > most:
        raise ScriptError(f"{where}: {key} has {len(value)} characters, at most {most}")
    return value


def _names(data: Mapping[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ScriptError(f'{where}: {key} is a list of names, as ["..."]')
    return tuple(value)


def _expect(data: Any, where: str) -> Expect:
    if not isinstance(data, dict):
        raise ScriptError(f"{where}: write what is expected as [step.expect]")
    lists = ("open", "closed", "shown", "gone", "on", "off", "changes")
    texts = ("step", "order", "verdict")
    _known(data, {*lists, *texts, "sees"}, where)
    expect = Expect(
        **{k: _text(data, k, where, MAX_TITLE) for k in texts},
        **{k: _names(data, k, where) for k in lists},
        sees=_text(data, "sees", where, MAX_TEXT),
    )
    if bool(expect.changes) != bool(expect.sees):
        raise ScriptError(f"{where}: changes and sees go together")
    return expect


def _detours(data: Any, where: str, target: str) -> tuple[Detour, ...]:
    if not isinstance(data, list) or not all(isinstance(d, dict) for d in data):
        raise ScriptError(f"{where}: write each detour as [[step.detour]]")
    if len(data) > MAX_DETOURS:
        raise ScriptError(f"{where}: at most {MAX_DETOURS} detours, not {len(data)}")
    out = []
    for d in data:
        _known(d, {f.name for f in fields(Detour)}, f"{where}, a detour")
        when = d.get("when")
        if when not in STANDS:
            raise ScriptError(f"{where}: a detour's when is one of {', '.join(STANDS)}")
        of = _text(d, "of", where, 300) or target
        if not of:
            raise ScriptError(f"{where}: a detour needs a target: the step has none")
        say = _text(d, "say", where, MAX_TEXT, needed=True)
        at, press = (_text(d, k, where, 300) for k in ("at", "test_press"))
        out.append(Detour(when, of, say, at, press, _text(d, "spoken", where, MAX_TEXT)))
    if len({(d.when, d.of) for d in out}) < len(out):
        raise ScriptError(f"{where}: two detours are for the same thing")
    return tuple(out)


def _options(data: Mapping[str, Any], where: str) -> tuple[str, ...]:
    """What the step offers to choose: entries of the kind setting, by the names of their spreads
    (``options.entries``; another kind is not built yet). A pick that was settled is not offered
    any more: it is fixed, or it is a person's setting, which they reach from the options of the
    box or the scriptpath."""
    value = data.get("options", [])
    if not isinstance(value, list):
        raise ScriptError(f'{where}: options is a list, as ["pace"]')
    try:
        names = settings(read_entry(item) for item in value)
    except EntryError as exc:
        raise ScriptError(f"{where}: options: {exc}") from None
    for name in names:
        if why := not_open(name):
            raise ScriptError(
                f"{where}: options: {name!r} is {why}, and no step offers it any more"
            )
    return names


def _also(data: Any, where: str, target: str) -> tuple[Also, ...]:
    if not isinstance(data, list) or not all(isinstance(d, dict) for d in data):
        raise ScriptError(f'{where}: also is a list, as [{{ target = "...", says = "..." }}]')
    out = []
    for d in data:
        _known(d, {"target", "says", "kind", "tick"}, f"{where}, also")
        kind = d.get("kind", TOGETHER)
        if kind not in KINDS:
            raise ScriptError(f"{where}: a label's kind is one of {', '.join(KINDS)}, not {kind!r}")
        says = _text(d, "says", where, MAX_LABEL, True)
        tick = d.get("tick")
        if tick is not None and not isinstance(tick, bool):
            raise ScriptError(f"{where}: a label's tick is true or false")
        out.append(Also(_text(d, "target", where, 300, True), says, kind, tick))
    own = [a.kind for a in out if a.kind != STANDING]
    if len(own) > MOST_ALSO:
        raise ScriptError(f"{where}: also names at most {MOST_ALSO} targets, not {len(own)}")
    if INSTEAD in own and (target or set(own) != {INSTEAD}):
        raise ScriptError(f'{where}: "instead" labels stand alone, at a step without a target')
    return tuple(out)


def _dim(data: Mapping[str, Any], where: str) -> float | None:
    dim = data.get("dim")
    if dim is None:
        return None
    if isinstance(dim, bool) or not isinstance(dim, int | float) or not 0 <= dim <= DIMMEST:
        raise ScriptError(f"{where}: dim is a number from 0 to {DIMMEST}")
    return float(dim)


def _step(data: Mapping[str, Any], n: int) -> ScriptStep:
    name = _text(data, "name", f"step {n}", 40, needed=True)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise ScriptError(f'step {n}: a name has small letters, digits and "-", not {name!r}')
    where = f"step {name}"
    _known(data, {f.name for f in fields(ScriptStep)}, where)
    wait = data.get("wait", NEXT)
    if wait not in WAITS:
        raise ScriptError(f"{where}: wait is one of {', '.join(WAITS)}, not {wait!r}")
    key = data.get("key", False)
    if not isinstance(key, bool):
        raise ScriptError(f"{where}: key is true or false")
    said = {
        "text": _text(data, "text", where, MAX_TEXT),
        "question": _text(data, "question", where, MAX_QUESTION),
        "spoken_question": _text(data, "spoken_question", where, MAX_QUESTION),
        "spoken": _text(data, "spoken", where, MAX_TEXT),
        "spoken_more": _text(data, "spoken_more", where, MAX_MORE),
        "target": _text(data, "target", where, 300),
        "test_press": _text(data, "test_press", where, 300),
        "until": _text(data, "until", where, 300),
        "needs": _text(data, "needs", where, 300),
        "missing": _text(data, "missing", where, MAX_TEXT),
        "only_if": _text(data, "only_if", where, 300),
    }
    if not said["text"] and (said["spoken"] or not said["question"]):
        raise ScriptError(f"{where}: text is missing: what is spoken can be read too")
    if said["spoken_more"] and not said["spoken"]:
        raise ScriptError(f"{where}: spoken_more goes on from spoken: give both")
    if said["spoken_question"] and not said["question"]:
        raise ScriptError(f"{where}: spoken_question goes with a question")
    if said["until"] and wait != NEXT:
        raise ScriptError(f'{where}: until goes with wait = "next"')
    if said["needs"] and wait != NEXT:
        raise ScriptError(f'{where}: needs goes with wait = "next"')
    if bool(said["needs"]) != bool(said["missing"]):
        raise ScriptError(f"{where}: needs and missing go together")
    if wait == PRESS and not said["target"]:
        raise ScriptError(f'{where}: wait = "press" needs the target the person presses')
    try:
        cues = read_cues(data.get("cues", []), said["spoken"], said["spoken_more"])
    except CueError as exc:
        raise ScriptError(f"{where}: {exc}") from None
    return ScriptStep(
        name,
        _text(data, "title", where, MAX_TITLE, needed=True),
        press=_names(data, "press", where),
        scope=_names(data, "scope", where),
        also=_also(data.get("also", []), where, said["target"]),
        options=_options(data, where),
        dim=_dim(data, where),
        wait=wait,
        key=key,
        cues=cues,
        expect=_expect(data.get("expect", {}), where),
        detour=_detours(data.get("detour", []), where, said["target"]),
        **said,
    )


def read_script(text: str) -> Script:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ScriptError(str(exc)) from None
    if data.get("kind") != KIND:
        raise ScriptError(f'kind is "{KIND}", not {data.get("kind")!r}')
    _known(data, {"kind", "title", "about", "spoken", "step"}, "the script")
    steps = data.get("step", [])
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        raise ScriptError("write each step as [[step]]")
    if not 1 <= len(steps) <= MAX_STEPS:
        raise ScriptError(f"a script has 1 to {MAX_STEPS} steps, not {len(steps)}")
    made = tuple(_step(s, n) for n, s in enumerate(steps, 1))
    names = [s.name for s in made]
    if twice := sorted({n for n in names if names.count(n) > 1}):
        raise ScriptError(f"two steps have the name {twice[0]}")
    standing = {a.target for s in made for a in s.also if a.kind == STANDING}
    if len(standing) > MOST_STANDING:
        raise ScriptError(f"a script has at most {MOST_STANDING} standing labels")
    return Script(
        _text(data, "title", "the script", MAX_TITLE, needed=True),
        made,
        _text(data, "about", "the script", MAX_TEXT),
        _text(data, "spoken", "the script", MAX_TEXT),
    )


def script_files(folder: Path | None) -> list[Path]:
    """The scripts in ``folder``, by name."""
    if folder is None or not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.toml") if p.is_file())


def load_script(path: Path) -> Script:
    try:
        if path.stat().st_size > MAX_FILE:
            raise ScriptError("the file is too large")
        return read_script(path.read_text(encoding="utf-8"))
    except ScriptError as exc:
        raise ScriptError(f"{path.name}: {exc}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ScriptError(f"{path.name}: it cannot be read: {exc}") from None
