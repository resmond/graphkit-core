"""Answers to a guide script's questions, kept as lines of JSON (no Qt; unit 1 of the live reviews,
qt-graphkit D93; 2026-12-19).

A step may ask a question (``ScriptStep.question``). The person answers it in the presenter's
window, in their own words; each answer is one line appended to a file, so nothing is lost when a
step is answered again (the last answer to a step counts; an empty one takes back those before):

    {"script": "Anchor, cell by cell", "file": "anchor.toml", "step": "panel-corner",
     "title": "A shrunk panel", "question": "...", "answer": "...", "at": "2026-12-19T12:00:00"}

The file lives outside any play-pen, so the answers outlast the run: they are read afterwards by a
person or an agent (the scriptlets' review of the through-lines grid).

**An offered answer that was chosen** (``options.entries``, the kind answer; 2026-12-31) is a line
with the same fields and two more: ``chosen``, what the entry says, and ``comment``, what was typed
with it (""). Its ``answer`` is both, as a person would write it: ``"No: the letters are too
small"``. A typed note has neither of the two, so what read the file before still reads it.

**Where the question asked to select nodes** (``speaking_box.selecting``) the line has
``selected``: which letter stood for which node, so that "a hides b" can be read later.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from graphkit_core.sequence.script import Script, ScriptStep

MAX_ANSWER = 4000  # characters


def together(chosen: str, comment: str = "") -> str:
    """An offered answer and the comment typed with it, as a person would write the two."""
    chosen, comment = chosen.strip(), comment.strip()
    return f"{chosen}: {comment}" if chosen and comment else chosen or comment


@dataclass(frozen=True)
class Answer:
    script: str
    file: str
    step: str
    title: str
    question: str
    answer: str
    at: str
    chosen: str = ""  # the offered answer that was clicked ("": the answer was typed)
    comment: str = ""  # what was typed with it
    selected: dict[str, str] = field(default_factory=dict)  # letter to node, where it was asked


class AnswerLog:
    """The answers to one script's questions, in ``path`` (made when the first is given)."""

    def __init__(self, path: Path, script: Script, file: str = "") -> None:
        self.path, self.script, self.file = Path(path), script, file

    def add(
        self,
        step: ScriptStep,
        answer: str,
        at: datetime | None = None,
        selected: Mapping[str, str] | None = None,
    ) -> Answer:
        """Keep ``answer`` to ``step``'s question; an empty answer is refused. ``selected``:
        the nodes that were selected for it, by their letters."""
        text = answer.strip()
        if not text:
            raise ValueError("an empty answer is not kept")
        return self._write(step, text, at, selected=selected)

    def choose(
        self, step: ScriptStep, chosen: str, comment: str = "", at: datetime | None = None
    ) -> Answer:
        """Keep an offered answer that the person clicked, with the comment they typed to it."""
        chosen, comment = chosen.strip(), comment.strip()
        if not chosen:
            raise ValueError("an offered answer says something")
        return self._write(step, together(chosen, comment), at, chosen, comment)

    def withdraw(self, step: ScriptStep, at: datetime | None = None) -> Answer | None:
        """The answer to ``step`` no longer counts: an empty one follows it, nothing is deleted.
        None: there was none."""
        return self._write(step, "", at) if self.last(step.name) else None

    def _write(
        self,
        step: ScriptStep,
        text: str,
        at: datetime | None,
        chosen: str = "",
        comment: str = "",
        selected: Mapping[str, str] | None = None,
    ) -> Answer:
        made = Answer(
            script=self.script.title,
            file=self.file,
            step=step.name,
            title=step.title,
            question=step.question,
            answer=text[:MAX_ANSWER],
            at=(at or datetime.now()).isoformat(timespec="seconds"),
            chosen=chosen,
            comment=comment[:MAX_ANSWER] if chosen else "",
            selected=dict(selected or {}),
        )
        line = asdict(made)
        if not chosen:  # a typed note: the line is as it always was
            del line["chosen"], line["comment"]
        if not made.selected:
            del line["selected"]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        return made

    def read(self) -> list[Answer]:
        """Every answer kept, oldest first (lines that cannot be read are left out)."""
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                data = json.loads(line)
                texts = {k: str(data.get(k, "")) for k in Answer.__dataclass_fields__}
                picked = data.get("selected")
                texts["selected"] = dict(picked) if isinstance(picked, dict) else {}
                out.append(Answer(**texts))
            except (ValueError, TypeError):
                continue
        return out

    def last(self, step: str) -> str:
        """The last answer given to ``step`` in this script ("" for none)."""
        return self._last(step).answer

    def last_chosen(self, step: str) -> str:
        """The offered answer that the last answer to ``step`` chose ("": it was typed, taken
        back, or there is none)."""
        return self._last(step).chosen

    def last_selected(self, step: str) -> dict[str, str]:
        """The nodes that the last answer to ``step`` had selected, by their letters."""
        return dict(self._last(step).selected)

    def _last(self, step: str) -> Answer:
        for a in reversed(self.read()):
            if a.step == step and a.script == self.script.title:
                return a
        return Answer(self.script.title, self.file, step, "", "", "", "")
