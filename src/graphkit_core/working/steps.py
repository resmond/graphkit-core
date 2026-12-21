"""A question made of several steps, as data: read its form and run its steps in order.

The form is codegraph's (``questions/README.md``, "Questions in several steps"): a TOML file with
the question, its ``[inputs]`` and its ``[[step]]`` tables. Each step has read-only Cypher, the
``inputs`` its parameters come from (``"inputs.<name>"``, or ``"<earlier step>.<column>"`` for that
column's distinct values), which columns make ``nodes`` and ``links``, and its known ``limits``.

This module knows nothing of any project: it reads the form and runs the steps through an
``ask`` function, ``(cypher, parameters) -> (columns, rows)``. A recording (the rows of one run
with the revision they came from, codegraph's ``--record``) is compiled the same way.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Rows = list[dict[str, Any]]
Ask = Callable[[str, dict[str, Any]], tuple[list[str], Rows]]

_NEEDED = {"id", "ask", "inputs", "cypher", "nodes", "limits"}
# Which part of an answer a step feeds: the same words in every question (codegraph's form), so
# that an answer is read by part and kind of edge, never by a question's step names
PARTS = ("subject", "reach", "shared", "members", "links", "history", "tests")


class StepsError(ValueError):
    pass


@dataclass(frozen=True)
class NodeSpec:
    key: str  # the column holding the node's id
    label: str
    about: Mapping[str, str]  # property -> the column holding it


@dataclass(frozen=True)
class LinkSpec:
    source: str  # column of the "from" end
    target: str  # column of the "to" end
    type: str  # the relationship's type, or "" when a column holds it
    about: Mapping[str, str]
    type_column: str = ""  # the column holding the type ({ column = "kind" } in the form)

    def type_of(self, row: Mapping[str, Any]) -> str:
        return str(row[self.type_column]) if self.type_column else self.type


@dataclass(frozen=True)
class Step:
    id: str
    ask: str
    inputs: Mapping[str, tuple[str, ...]]  # $name -> its sources
    cypher: str
    nodes: tuple[NodeSpec, ...]
    links: tuple[LinkSpec, ...]
    limits: tuple[str, ...]
    part: str = ""  # one of PARTS; "": none

    @property
    def columns(self) -> set[str]:
        out = {n.key for n in self.nodes} | {c for ln in self.links for c in (ln.source, ln.target)}
        out |= {ln.type_column for ln in self.links if ln.type_column}
        for part in (*self.nodes, *self.links):
            out |= set(part.about.values())
        return out


@dataclass(frozen=True)
class Question:
    id: str
    ask: str
    project: str
    inputs: Mapping[str, Mapping[str, Any]]  # name -> {ask, default?}
    steps: tuple[Step, ...]

    def in_part(self, part: str) -> tuple[Step, ...]:
        """The steps that feed one part of the answer, in order."""
        return tuple(s for s in self.steps if s.part == part)

    def step(self, step_id: str) -> Step:
        for s in self.steps:
            if s.id == step_id:
                return s
        raise KeyError(step_id)

    def given(self, values: Mapping[str, Any]) -> dict[str, Any]:
        """What the person gave, with the defaults filled in."""
        if extra := set(values) - set(self.inputs):
            raise StepsError(f"{self.id}: no such input {sorted(extra)}")
        out = {k: values.get(k, v.get("default")) for k, v in self.inputs.items()}
        if gone := sorted(k for k, v in out.items() if v is None):
            raise StepsError(f"{self.id}: give {gone}")
        return out


def _about(raw: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for a in raw or ():
        out.update({a: a} if isinstance(a, str) else dict(a))
    return out


def _link(name: str, sid: str, ln: Mapping[str, Any]) -> LinkSpec:
    kind = ln["type"]
    if isinstance(kind, Mapping):
        if set(kind) != {"column"}:
            raise StepsError(f"{name}, step {sid}: a link's type is a name, or {{ column = ... }}")
        return LinkSpec(ln["from"], ln["to"], "", _about(ln.get("about")), str(kind["column"]))
    return LinkSpec(ln["from"], ln["to"], str(kind), _about(ln.get("about")))


def parse(raw: Mapping[str, Any]) -> Question:
    """A question from its TOML tables, checked: every input names something earlier."""
    name = raw.get("id", "?")
    steps: list[Step] = []
    known: dict[str, set[str]] = {"inputs": set(raw.get("inputs", {}))}
    for s in raw.get("step", ()):
        sid = s.get("id", "?")
        if gone := _NEEDED - set(s):
            raise StepsError(f"{name}, step {sid}: no {sorted(gone)}")
        if sid in known:
            raise StepsError(f"{name}, step {sid}: the name is used twice")
        sources = {k: (v,) if isinstance(v, str) else tuple(v) for k, v in s["inputs"].items()}
        for source in (x for xs in sources.values() for x in xs):
            where, _, column = source.partition(".")
            if column not in known.get(where, ()):
                raise StepsError(f"{name}, step {sid}: input {source} is not from before it")
        if s.get("part", "") not in ("", *PARTS):
            raise StepsError(f"{name}, step {sid}: part must be one of {', '.join(PARTS)}")
        used = set(re.findall(r"\$(\w+)", s["cypher"])) - {"project"}
        if used != set(sources):
            raise StepsError(f"{name}, step {sid}: Cypher uses {sorted(used)}, not its inputs")
        step = Step(
            sid,
            s["ask"],
            sources,
            s["cypher"],
            tuple(NodeSpec(n["key"], n["label"], _about(n.get("about"))) for n in s["nodes"]),
            tuple(_link(name, sid, ln) for ln in s.get("links", ())),
            tuple(s["limits"]),
            s.get("part", ""),
        )
        known[sid] = step.columns
        steps.append(step)
    if not steps:
        raise StepsError(f"{name}: no steps")
    return Question(
        name, raw.get("ask", ""), raw.get("project", ""), raw.get("inputs", {}), tuple(steps)
    )


def load(path: Path) -> Question:
    return parse(tomllib.loads(Path(path).read_text()))


def run(question: Question, values: Mapping[str, Any], ask: Ask) -> dict[str, Rows]:
    """Each step's rows, in order; a later step's parameters come from earlier rows."""
    start = question.given(values)
    found: dict[str, Rows] = {}
    for step in question.steps:
        params: dict[str, Any] = {"project": question.project}
        for name, sources in step.inputs.items():
            if sources[0].startswith("inputs."):
                params[name] = start[sources[0].removeprefix("inputs.")]
                continue
            pairs = [s.split(".", 1) for s in sources]
            column = [row[col] for sid, col in pairs for row in found[sid]]
            params[name] = list(dict.fromkeys(v for v in column if v is not None))
        columns, rows = ask(step.cypher, params)
        if set(columns) != step.columns:
            odd = sorted(set(columns) ^ step.columns)
            raise StepsError(
                f"{question.id}, step {step.id}: returned and described differ in {odd}"
            )
        found[step.id] = rows
    return found
