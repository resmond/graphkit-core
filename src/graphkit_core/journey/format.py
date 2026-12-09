"""The journey file: TOML, checked strictly; every problem is reported with its place.

name = "from-top-to-[x]"
description = "The overview a technical presentation starts from, then down to [x]."

[[guesses]]
name = "overview"                    # unique in the file
label = "Overview"                   # the button's text
question = "What does the top look like?"
answer = "One node per component, in layers; tests and tools left out."
shows = "The layers, and which libraries carry the weight."   # what the view reveals
chat = "The components on screen and the heaviest dependencies."  # what the chat is told
needs = ["Line width that follows the number of includes"]  # not built yet
perspective = "perspectives/components.toml"   # relative to this file, or a saved name
params = { split_qt = false }        # fill the perspective's placeholders
select = ["Component:Gui"]           # node ids selected afterwards
panels = { show = ["properties"], hide = ["cypher", "console"] }
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PANELS = ("cypher", "console", "lenses", "properties")
TOP = ("name", "description", "guesses")
GUESS = (
    "name",
    "label",
    "question",
    "answer",
    "shows",
    "chat",
    "needs",
    "perspective",
    "params",
    "select",
    "panels",
)
PANEL_KEYS = ("show", "hide")


class JourneyError(ValueError):
    pass


@dataclass(frozen=True)
class Guess:
    name: str
    label: str
    answer: str
    question: str = ""
    shows: str = ""
    chat: str = ""
    needs: tuple[str, ...] = ()
    perspective: str | None = None  # a file (absolute once loaded) or a saved name
    params: Mapping[str, Any] = field(default_factory=dict)
    select: tuple[str, ...] = ()
    show_panels: tuple[str, ...] = ()
    hide_panels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Journey:
    name: str
    guesses: tuple[Guess, ...]
    description: str = ""
    path: Path | None = None

    def guess(self, name: str) -> Guess:
        for g in self.guesses:
            if g.name == name:
                return g
        raise KeyError(f"{self.name}: no guess {name!r}; has {[g.name for g in self.guesses]}")


def _text(where: str, d: Mapping[str, Any], key: str, required: bool = False) -> str:
    v = d.get(key, "")
    if not isinstance(v, str) or (required and not v.strip()):
        raise JourneyError(f"{where}.{key}: {'required ' if required else ''}text")
    return v.strip()


def _names(where: str, v: Any, allowed: tuple[str, ...] | None = None) -> tuple[str, ...]:
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise JourneyError(f"{where}: a list of text")
    if allowed is not None:
        bad = [x for x in v if x not in allowed]
        if bad:
            raise JourneyError(f"{where}: {bad} unknown; one of {', '.join(allowed)}")
    return tuple(v)


def _guess(where: str, d: Any, base: Path | None) -> Guess:
    if not isinstance(d, Mapping):
        raise JourneyError(f"{where}: a table")
    unknown = sorted(set(d) - set(GUESS))
    if unknown:
        raise JourneyError(f"{where}: unknown keys {unknown}; allowed: {', '.join(GUESS)}")
    perspective = d.get("perspective")
    if perspective is not None:
        if not isinstance(perspective, str) or not perspective.strip():
            raise JourneyError(f"{where}.perspective: a file or a saved perspective's name")
        if perspective.endswith(".toml") and base is not None:
            perspective = str((base / perspective).resolve())
    params = d.get("params", {})
    if not isinstance(params, Mapping):
        raise JourneyError(f"{where}.params: a table")
    panels = d.get("panels", {})
    if not isinstance(panels, Mapping) or set(panels) - set(PANEL_KEYS):
        raise JourneyError(f"{where}.panels: a table with show and hide")
    show = _names(f"{where}.panels.show", panels.get("show", []), PANELS)
    hide = _names(f"{where}.panels.hide", panels.get("hide", []), PANELS)
    if set(show) & set(hide):
        raise JourneyError(f"{where}.panels: {sorted(set(show) & set(hide))} shown and hidden")
    return Guess(
        name=_text(where, d, "name", required=True),
        label=_text(where, d, "label", required=True),
        answer=_text(where, d, "answer", required=True),
        question=_text(where, d, "question"),
        shows=_text(where, d, "shows"),
        chat=_text(where, d, "chat"),
        needs=_names(f"{where}.needs", d.get("needs", [])),
        perspective=perspective,
        params=dict(params),
        select=_names(f"{where}.select", d.get("select", [])),
        show_panels=show,
        hide_panels=hide,
    )


def parse_journey(data: Mapping[str, Any], base: Path | None = None, where: str = "") -> Journey:
    """A journey from its dict form (as TOML gives it); ``base``: where relative perspective
    files are found."""
    w = where or "journey"
    unknown = sorted(set(data) - set(TOP))
    if unknown:
        raise JourneyError(f"{w}: unknown keys {unknown}; allowed: {', '.join(TOP)}")
    guesses = data.get("guesses")
    if not isinstance(guesses, list) or not guesses:
        raise JourneyError(f"{w}: at least one [[guesses]]")
    parsed = tuple(_guess(f"{w}: guesses[{i}]", g, base) for i, g in enumerate(guesses))
    names = [g.name for g in parsed]
    if len(names) != len(set(names)):
        raise JourneyError(f"{w}: a guess name is used twice: {names}")
    return Journey(_text(w, data, "name", required=True), parsed, _text(w, data, "description"))


def load_journey(path: str | Path) -> Journey:
    p = Path(path)
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise JourneyError(f"{p.name}: {exc}") from exc
    j = parse_journey(data, p.resolve().parent, p.name)
    return Journey(j.name, j.guesses, j.description, p.resolve())


def guess_text(guess: Guess) -> str:
    """A guess as Markdown, for a host to show beside the view."""
    parts = []
    if guess.question:
        parts.append(f"**Question.** {guess.question}")
    parts.append(f"**Best guess.** {guess.answer}")
    if guess.shows:
        parts.append(f"**What the view shows.** {guess.shows}")
    if guess.chat:
        parts.append(f"**What the chat would be told.** {guess.chat}")
    if guess.needs:
        parts.append("**Not built yet.**\n\n" + "\n".join(f"- {n}" for n in guess.needs))
    return "\n\n".join(parts)
