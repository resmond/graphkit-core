---
id: brief-2026-12-21-working-graph-engine-first-slice
kind: brief
track: T2
status: done
closed_by: graphkit-core@b7bc3e8
read_first:
  - src/graphkit_core/model/graph.py
  - src/graphkit_core/schema/walk.py
  - src/graphkit_core/live/__init__.py
  - src/graphkit_core/sources/protocol.py
  - ../qt-graphkit-app/research/rules-engine/one-chain.md
---
# Brief: the working-graph engine, first slice

**Acting repository:** graphkit-core. **Second of two.** The first is
**brief-2026-12-21-question-in-steps** in codegraph (`docs/briefs/`): it settles the form of a question made of several
steps, writes the one used here, and records its results. Until it is done, points 2, 3 and 5 of "To build" can start on
a small hand-made graph. The app (qt-graphkit-app) does not change in this slice.

## The goal

One real question, answered by joining several queries in local memory:

> *If I change this FreeCAD object's `execute()`, what else is affected, which tests would notice, and who knows this
> code?*

It works for any FreeCAD object type by name, and it reproduces the answer for `PartDesign::Pad` that was worked out by
hand (below).

## What it is

The **working-graph engine** is a local engine beside Neo4j, never instead of it. The server keeps facts. The engine
asks many queries, joins their results and works out more from them, without writing any of it back.

| Word | Meaning |
|---|---|
| **working graph** | the reshaped copy in local memory that results are built up in |
| **compilation** | joining results along real edges that span separate queries |
| **derivation**, **derived edge** | adding relationships by logic or an algorithm that are not in the source |
| **materialising** | deliberately storing derived edges worth keeping (not in this slice) |
| **walk** | going from node to adjacent node |

Deciding *what to ask and when* belongs to a separate partner, the intent-engine. This engine answers.

## Decided by the owner (2026-12-21)

- The name; the question; Pad as the first object; the intent-engine as a separate partner.
- Python. Rust only later, and only for a part that proves to need it.
- The engine here, for any source. The FreeCAD question in codegraph, as data: nothing in this repository names a
  FreeCAD type, except test data.

## To build

1. **Steps compiled into one graph.** The seven steps below run in order, and a later one can take its input from an
   earlier result (step 2 starts from what step 1 found). Every node and edge says which step it came from, and the graph
   says which revision was loaded.
2. **Edges that can be derived.** `Node` has `computed`; `Edge` has nothing like it. A derived edge names its rule and
   the edges it rests on, and can be thrown away without touching a fact.
3. **One derivation: *would notice*,** from a test to a function, with a strength.
4. **Blind spots in the answer.** Each step can carry its known limits, and they appear beside the results.
5. **One answer in four parts:** affected, would notice, who knows, not seen. Plain data, with a short text form. Asking
   "why is this here?" of any item gives its step, or its rule and the edges beneath it.

**Not in this slice:** a window or a view, saved lenses, an MCP tool, the engine choosing its own steps, keeping results
between runs, Rust.

## Pad, worked out by hand

FreeCAD at `d24e6c55fc`, read from the graph on 2026-12-21; each query took at most about 0.3 s.

| Step | Asked | Found |
|---|---|---|
| 1 | What does `PartDesign::Pad::execute` call? | One project function of substance: `PartDesign::FeatureExtrude::buildExtrusion` (the function is one line, `FeaturePad.cpp:121`; the other two calls combine its option flags) |
| 2 | Who else calls that? | Only `PartDesign::Pocket::execute` |
| 3 | What does it call in turn? | 52 named project functions. Three have no other caller: `generateSingleExtrusionSide`, `computeDirection`, `updateProperties`. At the other end, `Base::Console` has 1,369 callers |
| 4 | What does it write? | `Part::Feature::Shape`, `FeatureAddSub::AddSubShape`, `FeatureExtrude::Direction`, `FeatureRefine::rawShape`, `Data::ComplexGeoData::Tag` (and a logging variable, which is noise) |
| 5 | Which tests create a Pad? | 78, in 25 files; 14 of them in `TestPad.py` |
| 6 | Which tests create a Pocket but no Pad? | 4 |
| 7 | Who knows the files? | `FeaturePad.cpp`: 104 commits, 27 authors. `FeatureExtrude.cpp`: 79 commits, 22 authors |

**The answer has two halves, and no single query shows that:**

| | Change in `Pad::execute` | Change in `buildExtrusion` |
|---|---|---|
| Types affected | Pad | Pad and Pocket |
| Tests that create one of them | 78 | 82 |

In a user's model, features built on the Pad can change as well, because `Shape` is what they build on.

**Not seen by the graph:**
- **The Pad command.** No function outside the tests appears to create a Pad. `prepareProfileBased` in
  `src/Mod/PartDesign/Gui/Command.cpp` does, with the type's name built from a variable (codegraph
  `docs/graph-gaps.md`, 2026-12-21).
- **The recompute.** FreeCAD calls `execute()` through the virtual method, so no C++ test reaches it over `CALLS`. "The
  test creates the type" is used in its place.
- **History is per file,** not per function, and only the top three author names are kept.

The queries behind these steps are in the codegraph brief.

## Watch for

- **The graph is reloaded every night,** so the numbers will move. Test the engine against results **recorded** from one
  revision; keep a live run as a separate check that the shape of the answer holds.
- **Not every type has its own `execute()`:** `Part::Cut` inherits it. The question has to follow the base class, or say
  that it could not.
- **Reuse before adding.** `Graph` already merges and tracks what is missing (`missing`, `left_out`), `Walk` is a route as
  data, and `LiveGraph` works conclusions out again where a change reaches. Say why, if one of them does not fit.

## For the owner to decide, at the start

1. **How strong is "would notice"?** Proposed: two strengths. *About it*: the test creates the type and its file is
   named after it (`TestPad.py`, `Pad.cpp`). *Uses it*: it only creates one.
2. **Where does step 3 stop?** Proposed: report the functions with no other caller, and only count the rest. Any other
   line is a way of looking, not a fact.

## Done when

- The engine answers for Pad from recorded results: Pocket, 78 and 82 tests, the three functions of its own, the history,
  and the blind spots.
- It also answers live for two other types, one of them inheriting its `execute()`, or says plainly what it could not
  follow.
- Every item can say why it is there.
- This repository's checks pass, and the owner has read one answer and found it useful.
