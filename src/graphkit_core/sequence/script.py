"""A guide script from its file: ``<name>.toml`` (no Qt; unit 1 of the live reviews, qt-graphkit
D49, D93).

    kind = "guide script"
    title = "Judging a proposed change"
    about = "..."                        # what the person is asked before it starts
    spoken = "..."                       # the same, for the ear
    level = "journeyman"                 # for whom it was written (``telling.LEVELS``); nothing
                                         # follows from it yet

    [[step]]
    name = "change"                      # small letters, digits and "-"
    title = "The change itself"
    key = true                           # drawn larger
    press = ["review.step:Change"]       # the guide presses these first, to get there; one that
                                         # stays down is pressed only if it is up, and with "off"
                                         # behind it ("panel.lenses off") only if it is down
    target = "change:src/a.h;new=49"     # what it then points at
    text = "..."                         # beside it, in Markdown; what explains, and is said
                                         # on the first pass only, stands in <first>...</first>
                                         # (``telling``), here, in ``spoken``, in ``spoken_more``
                                         # and in the script's own ``about`` and ``spoken``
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
                                         # (entries of the kind setting)
                                         # that are still open (not fixed, nor a person's setting)
    # and answers that it offers to its question, each kept with one click:
    # options = [{ kind = "answer", says = "Yes" }, { kind = "answer", says = "No" }]
    select = { of = ["node:a", "node:b", "node:c"], count = 2 }   # the question asks the person
                                         # to select so many of these nodes: they are lit, each
                                         # selected one has a letter, and the answer refers to
                                         # them by it; Next goes on once so many are selected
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

A script is read for a pass (``telling``): on a repeat it has fewer words, and keeps the steps in
all their words beside them (``Script.whole``), for the person who asks to have one explained again
(``Script.explained``).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

from graphkit_core.cues import Cue, CueError, read_cues, stands
from graphkit_core.guide import MAX_MORE, MAX_QUESTION, MAX_TEXT, MAX_TITLE, STANDS
from graphkit_core.options.entries import Entry, EntryError, answers, settings
from graphkit_core.options.entries import read as read_entry
from graphkit_core.sequence.telling import (
    FIRST,
    REPEAT,
    Telling,
    TellingError,
    check_level,
    marked,
    told,
)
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
from graphkit_core.speaking_box.selecting import FULL, Select, SelectError
from graphkit_core.speaking_box.selecting import asks as asks_select
from graphkit_core.speaking_box.selecting import read as read_select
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
    answers: tuple[Entry, ...] = ()  # offered to its question: named among its ``options``
    select: Select | None = None  # the nodes its question asks to select from, and how many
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
        return Around(self.scope, self.also, self.dim, self.options, self.answers, self.select)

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
    level: str = ""  # for whom it was written (``telling.LEVELS``; "": not said)
    telling: Telling = Telling()  # who is there, and which pass this is
    whole: tuple[ScriptStep, ...] = ()  # on a repeat: the steps in all their words

    def step(self, name: str) -> ScriptStep:
        return next(s for s in self.steps if s.name == name)

    def left_out(self, name: str) -> bool:
        """Whether this step leaves out what only a first pass says."""
        return any(s.name == name and s != self.step(name) for s in self.whole)

    def explained(self, name: str) -> Script:
        """The same script with this step in all its words: the person asked to have it explained
        again."""
        whole = {s.name: s for s in self.whole}
        steps = tuple(whole.get(s.name, s) if s.name == name else s for s in self.steps)
        return replace(self, steps=steps)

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


def _told(
    data: Mapping[str, Any], key: str, where: str, most: int, needed: bool = False
) -> tuple[str, str]:
    """A text that may hold parts for the first pass only: as it is told then, and on a repeat."""
    raw = _text(data, key, where, 10 * most)
    try:
        first, repeat = told(raw, FIRST).strip(), told(raw, REPEAT)
    except TellingError as exc:
        raise ScriptError(f"{where}: {key}: {exc}") from None
    first = _text({key: first}, key, where, most, needed)
    if first and not repeat and key != "spoken_more":
        raise ScriptError(f"{where}: {key} is all for the first pass: a repeat needs words too")
    return first, repeat


def _every_pass(data: Mapping[str, Any], key: str, where: str, most: int) -> str:
    """A text that is the same at every pass."""
    value = _text(data, key, where, most)
    if marked(value):
        raise ScriptError(f"{where}: {key} is said at every pass: nothing in it is for the first")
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
        say = _every_pass(d, "say", f"{where}, a detour", MAX_TEXT)
        if not say:
            raise ScriptError(f"{where}: say is missing")
        at, press = (_text(d, k, where, 300) for k in ("at", "test_press"))
        spoken = _every_pass(d, "spoken", f"{where}, a detour", MAX_TEXT)
        out.append(Detour(when, of, say, at, press, spoken))
    if len({(d.when, d.of) for d in out}) < len(out):
        raise ScriptError(f"{where}: two detours are for the same thing")
    return tuple(out)


def _select(
    data: Mapping[str, Any], where: str, said: dict[str, str], wait: str, offers: bool
) -> Select | None:
    """What the step's question asks the person to select (``speaking_box.selecting``). It needs
    a question, goes on with Next, and does not stand beside offered answers. Unless the script
    says what the step needs, it needs the selection to be full, and says what is asked."""
    if "select" not in data:
        return None
    try:
        select = read_select(data["select"])
    except SelectError as exc:
        raise ScriptError(f"{where}: {exc}") from None
    if not said["question"]:
        raise ScriptError(f"{where}: select goes with a question, and there is none")
    if wait != NEXT:
        raise ScriptError(f'{where}: select goes with wait = "next"')
    if offers:
        raise ScriptError(f"{where}: a step asks to select or offers answers, not both")
    if not said["needs"]:
        said["needs"], said["missing"] = FULL, asks_select(select)
    return select


def _options(
    data: Mapping[str, Any], where: str, question: str
) -> tuple[tuple[str, ...], tuple[Entry, ...]]:
    """What the step offers to choose (``options.entries``): its settings, by the names of their
    spreads, and the answers it offers to its question. A kind that is not built yet is refused.
    A pick that was settled is not offered any more: it is fixed, or it is a person's setting,
    which they reach from the options of the box or the scriptpath. An answer needs a question,
    and no two say the same."""
    value = data.get("options", [])
    if not isinstance(value, list):
        raise ScriptError(f'{where}: options is a list, as ["pace"]')
    try:
        entries = [read_entry(item) for item in value]
    except EntryError as exc:
        raise ScriptError(f"{where}: options: {exc}") from None
    names, offered = settings(entries), answers(entries)
    for name in names:
        if why := not_open(name):
            raise ScriptError(
                f"{where}: options: {name!r} is {why}, and no step offers it any more"
            )
    if offered and not question:
        raise ScriptError(
            f"{where}: options: an answer is offered to a question, and there is none"
        )
    said = [e.says for e in offered]
    if twice := next((s for s in said if said.count(s) > 1), ""):
        raise ScriptError(f"{where}: options: two answers say {twice!r}")
    return names, offered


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


def _step(data: Mapping[str, Any], n: int) -> tuple[ScriptStep, ScriptStep]:
    """The step in all its words, and as it is told on a repeat (the same, where nothing in it is
    for the first pass only)."""
    name = _text(data, "name", f"step {n}", 40, needed=True)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise ScriptError(f'step {n}: a name has small letters, digits and "-", not {name!r}')
    where = f"step {name}"
    _known(data, {f.name for f in fields(ScriptStep)} - {"answers"}, where)
    wait = data.get("wait", NEXT)
    if wait not in WAITS:
        raise ScriptError(f"{where}: wait is one of {', '.join(WAITS)}, not {wait!r}")
    key = data.get("key", False)
    if not isinstance(key, bool):
        raise ScriptError(f"{where}: key is true or false")
    passes = {
        "text": _told(data, "text", where, MAX_TEXT),
        "spoken": _told(data, "spoken", where, MAX_TEXT),
        "spoken_more": _told(data, "spoken_more", where, MAX_MORE),
    }
    said = {
        **{key: first for key, (first, _repeat) in passes.items()},
        "question": _every_pass(data, "question", where, MAX_QUESTION),
        "spoken_question": _every_pass(data, "spoken_question", where, MAX_QUESTION),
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
    options, offered = _options(data, where, said["question"])
    select = _select(data, where, said, wait, bool(offered))
    whole = ScriptStep(
        name,
        _text(data, "title", where, MAX_TITLE, needed=True),
        press=_names(data, "press", where),
        scope=_names(data, "scope", where),
        also=_also(data.get("also", []), where, said["target"]),
        options=options,
        answers=offered,
        select=select,
        dim=_dim(data, where),
        wait=wait,
        key=key,
        cues=cues,
        expect=_expect(data.get("expect", {}), where),
        detour=_detours(data.get("detour", []), where, said["target"]),
        **said,
    )
    less = {key: repeat for key, (_first, repeat) in passes.items()}
    heard = tuple(c for c in cues if stands(c.say, less["spoken"], less["spoken_more"]))
    return whole, replace(whole, cues=heard, **less)


def read_script(text: str, telling: Telling | None = None) -> Script:
    """The script as it is told on this trip through it (left out: a first pass)."""
    telling = telling or Telling()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ScriptError(str(exc)) from None
    if data.get("kind") != KIND:
        raise ScriptError(f'kind is "{KIND}", not {data.get("kind")!r}')
    _known(data, {"kind", "title", "about", "spoken", "level", "step"}, "the script")
    steps = data.get("step", [])
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        raise ScriptError("write each step as [[step]]")
    if not 1 <= len(steps) <= MAX_STEPS:
        raise ScriptError(f"a script has 1 to {MAX_STEPS} steps, not {len(steps)}")
    both = tuple(_step(s, n) for n, s in enumerate(steps, 1))
    made = tuple(whole for whole, _less in both)
    names = [s.name for s in made]
    if twice := sorted({n for n in names if names.count(n) > 1}):
        raise ScriptError(f"two steps have the name {twice[0]}")
    standing = {a.target for s in made for a in s.also if a.kind == STANDING}
    if len(standing) > MOST_STANDING:
        raise ScriptError(f"a script has at most {MOST_STANDING} standing labels")
    about, spoken = (_told(data, key, "the script", MAX_TEXT) for key in ("about", "spoken"))
    try:
        level = check_level(_text(data, "level", "the script", 40))
    except TellingError as exc:
        raise ScriptError(f"the script: {exc}") from None
    title = _text(data, "title", "the script", MAX_TITLE, needed=True)
    if telling.first:
        return Script(title, made, about[0], spoken[0], level, telling)
    less = tuple(less for _whole, less in both)
    return Script(title, less, about[1], spoken[1], level, telling, whole=made)


def script_files(folder: Path | None) -> list[Path]:
    """The scripts in ``folder``, by name."""
    if folder is None or not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.toml") if p.is_file())


def load_script(path: Path, telling: Telling | None = None) -> Script:
    try:
        if path.stat().st_size > MAX_FILE:
            raise ScriptError("the file is too large")
        return read_script(path.read_text(encoding="utf-8"), telling)
    except ScriptError as exc:
        raise ScriptError(f"{path.name}: {exc}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ScriptError(f"{path.name}: it cannot be read: {exc}") from None
