# Step vocabularies after two questions (working-graph engine, second slice)

2026-12-21. The engine's requirement 5: every kind of step is plain data now, and one vocabulary is the goal,
reached once a second question shows what the kinds share. Question A (*what does a change to `execute()` reach*)
and question C (*does a module hang together the way its folders say*) are that evidence. What follows is a
reading of them; the proposal at the end is not agreed.

## The kinds there are

| Kind | Where | Does | A step is |
|---|---|---|---|
| codegraph's questions in steps (`questions/in-steps/*.toml`) | the server | asks | Cypher, its inputs (the person's, or an earlier step's column), which columns make nodes and links, its part of the answer, its limits |
| `Walk` (`schema/walk.py`) | the server (as Cypher) or in memory | asks, walks | a focus (label and property values, or node ids), then steps: a relationship, a direction, a label to keep, a cap |
| the backstage `wisdom` draft's steps | in memory | walks | `follow` (an axis, a relation, a depth), `where_kind`, `where_tag`, `select`, `take`; code only as a named function |
| live rules (`live/rules.py`) | in memory | concludes | a rule that names what it needs (facts, edges, the situation, earlier conclusions) and gives one conclusion per node |
| the engine's derivations (`working/derive.py`, `working/grouping.py`) | in memory | derives | a named rule with settings as data (`GroupingRule`); its edges name it and the edges they rest on |

## What the two questions needed

Twelve steps, by my reading of their Cypher:

| | Steps | Fits a `Walk` as it is | With a filter on a property and a count | Needs Cypher |
|---|---|---|---|---|
| A, change-execute | 8 | writes, tests (tests with a filter on `test`) | calls, inside, shared (counted callers, a threshold) | execute (the nearest `execute()` up the inheritance chain), types (no override in between), history (a node looked up by path: a focus, not a walk) |
| C, hangs-together | 4 | files (a focus: label and `module`) | together (a filter on `n` of an edge) | links (symbols lifted to their files, counted by pair and kind), history (as in A) |

So about a third fit a `Walk` today; two small additions (a `where` on node and edge properties, and a count column)
would take it to about two thirds. The rest need what a walk does not do: the nearest match up a chain, a pattern
that must *not* be there, lifting a symbol to the file it sits in, and grouping rows into counts.

## What they share

- **Asking** (codegraph's steps, `Walk`, the wisdom steps) is one idea three times: start somewhere, follow a
  relationship in a direction, keep some, stop early. The differences are where it runs and how far it reaches.
- **The envelope** of codegraph's steps is what the engine needed most, and the walk has none of it: where each
  input comes from, which columns make nodes and links, which part of the answer a step feeds, and what it cannot
  see. A `Walk` could sit inside that envelope in place of the Cypher.
- **Concluding and deriving** (live rules, would-notice, groupings) are a different layer: they work from what is
  held and ask the server nothing. What they share is a named rule with settings as data and, for derivations, the
  edges a conclusion rests on.

## Proposed (not agreed)

Two vocabularies, not one:

1. **Asking:** codegraph's step envelope around a body that is either a walk (focus, follow, where, keep, cap, plus
   *count* and *lift*) or, where a walk cannot say it, Cypher, as the wisdom draft keeps code: named and visible,
   never hidden. The engine and the view would both read the walk form; Cypher stays the way out.
2. **Concluding:** a named rule, its settings as data, what it needs, and the edges each conclusion rests on. The
   live rules' `needs` and the derivations' `rests_on` are the same idea seen from before and after.

What would decide it: whether the third question (B, a LinuxCNC command's path across languages) fits the same two.
