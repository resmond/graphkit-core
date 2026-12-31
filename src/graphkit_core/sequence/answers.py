"""Answers to a guide script's questions, kept as lines of JSON (no Qt; unit 1 of the live reviews,
qt-graphkit D93; 2026-12-19).

A step may ask a question (``ScriptStep.question``). The person answers it in the presenter's
window, in their own words; each answer is one line appended to a file, so nothing is lost when a
step is answered again (the last answer to a step counts; an empty one takes back those before):

    {"script": "Anchor, cell by cell", "file": "anchor.toml", "step": "panel-corner",
     "title": "A shrunk panel", "question": "...", "answer": "...", "at": "2026-12-19T12:00:00"}

The file lives outside any play-pen, so the answers outlast the run: they are read afterwards by a
person or an agent (the scriptlets' review of the through-lines grid).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from graphkit_core.sequence.script import Script, ScriptStep

MAX_ANSWER = 4000  # characters


@dataclass(frozen=True)
class Answer:
    script: str
    file: str
    step: str
    title: str
    question: str
    answer: str
    at: str


class AnswerLog:
    """The answers to one script's questions, in ``path`` (made when the first is given)."""

    def __init__(self, path: Path, script: Script, file: str = "") -> None:
        self.path, self.script, self.file = Path(path), script, file

    def add(self, step: ScriptStep, answer: str, at: datetime | None = None) -> Answer:
        """Keep ``answer`` to ``step``'s question; an empty answer is refused."""
        text = answer.strip()
        if not text:
            raise ValueError("an empty answer is not kept")
        return self._write(step, text, at)

    def withdraw(self, step: ScriptStep, at: datetime | None = None) -> Answer | None:
        """The answer to ``step`` no longer counts: an empty one follows it, nothing is deleted.
        None: there was none."""
        return self._write(step, "", at) if self.last(step.name) else None

    def _write(self, step: ScriptStep, text: str, at: datetime | None) -> Answer:
        made = Answer(
            script=self.script.title,
            file=self.file,
            step=step.name,
            title=step.title,
            question=step.question,
            answer=text[:MAX_ANSWER],
            at=(at or datetime.now()).isoformat(timespec="seconds"),
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(made), ensure_ascii=False) + "\n")
        return made

    def read(self) -> list[Answer]:
        """Every answer kept, oldest first (lines that cannot be read are left out)."""
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                data = json.loads(line)
                out.append(Answer(**{k: str(data.get(k, "")) for k in Answer.__dataclass_fields__}))
            except (ValueError, TypeError):
                continue
        return out

    def last(self, step: str) -> str:
        """The last answer given to ``step`` in this script ("" for none)."""
        for a in reversed(self.read()):
            if a.step == step and a.script == self.script.title:
                return a.answer
        return ""
