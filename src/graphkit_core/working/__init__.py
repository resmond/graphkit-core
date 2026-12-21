"""The working-graph engine: a local engine beside a graph database, never instead of it.

The server keeps facts. The engine asks many queries, joins their results and works out more from
them, without writing any of it back.

- **working graph**: the reshaped copy in local memory that results are built up in
  (``WorkingGraph``, on the model's ``Graph``).
- **compilation**: joining results along real edges that span separate queries
  (``compile_record``, ``compile_live``; the steps are data, ``steps.load``).
- **derivation**, **derived edge**: relationships added by a rule, not in the source
  (``derive.would_notice``; ``Edge.rule``, ``Edge.rests_on``, ``Graph.discard_derived``).
- **walk**: going from node to adjacent node (``schema.walk``).
- **candidate lens**: a way of looking kept as its rule and revision, rebuilt from facts
  (``candidate``; the first: groupings of a module's files, ``grouping`` and ``folders``).

Which answer a question gets follows its parts: ``subject`` (what a change reaches, ``answer``)
or ``members`` (does it hang together, ``folders.folders_answer``, with the ``[analysis]`` extra).

Deciding what to ask and when belongs to a separate partner (the intent-engine); this answers.

    question = load(Path("change-execute.toml"))
    wg = compile_record(question, json.loads(Path("recorded.json").read_text()))
    a = answer(wg)
    print(a.text()); print(why_text(wg, a.would_notice[0].ids[0]))
"""

from graphkit_core.working.answer import Answer, Half, Item, Reading, answer, why, why_text
from graphkit_core.working.compile import (
    WorkingGraph,
    compile_live,
    compile_record,
    compile_rows,
)
from graphkit_core.working.derive import ABOUT, USES, WOULD_NOTICE, Edges, would_notice
from graphkit_core.working.steps import Question, Step, StepsError, load, parse, run

__all__ = [
    "ABOUT",
    "USES",
    "WOULD_NOTICE",
    "Answer",
    "Edges",
    "Half",
    "Item",
    "Question",
    "Reading",
    "Step",
    "StepsError",
    "WorkingGraph",
    "answer",
    "compile_live",
    "compile_record",
    "compile_rows",
    "load",
    "parse",
    "run",
    "why",
    "why_text",
    "would_notice",
]
