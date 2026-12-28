---
id: brief-2026-12-28-layout-segments
kind: brief
track: T2
status: open
read_first:
  - CLAUDE.md
  - ~/src/drafts/requirements-shaping-tools/next-step/layout/segments/README.md
  - ~/src/drafts/requirements-shaping-tools/next-step/layout/segments/common.py
  - ~/src/drafts/requirements-shaping-tools/next-step/layout/segments/flow.py
  - ~/src/drafts/requirements-shaping-tools/next-step/layout/segments/test_segments.py
  - ~/src/drafts/requirements-shaping-tools/next-step/layout/our-inventory.md
  - src/graphkit_core/model/layout.py
  - src/graphkit_core/model/packed.py
  - src/graphkit_core/perspective/compose.py
  - tests/test_layout.py
---
# Brief: layout segments that answer in one form and can be joined

**Acting repository:** graphkit-core. **Goes first.** A brief in qt-graphkit may follow, to draw links through the points this one
returns. It is not written; nothing in the hosts has to change for this brief to be done.

## Why
Our placing methods grew one at a time and cannot be combined. `layered_layout` returns corners, `packed_tree` and `arrange`
return centres, `nest_layout` gives every item one size, and none says how much room it took or where something else may attach.

Five **layout segments** were built in the drafts and tried on our own data. Each takes items with sizes and answers in one form,
so the result of one can stand inside another: trees hung from a timeline, columns inside a frame. The drafts have the code,
33 checks and pictures. **This is a rewrite from that trial, not a copy of its code.**

| Group | Kinds |
|---|---|
| **Grouping layouts:** place says what belongs together | labelled columns (turned: rows), boxes in boxes |
| **Linking layouts:** place follows the links or the order | one-way tree, spine with side groups, layered flow |

## Decided by the owner, 2026-12-28
- **The names:** layout segments, grouping layouts, linking layouts; a segment is a **kind**, its versions are **variations**.
- **Boxes in boxes keep the order given,** even where that leaves room empty.
- **Frames wrap at a set width,** so that a new item does not rearrange the others. A proportion is for a first picture only.
- **Links that skip a layer get room of their own,** so that none runs behind an item it does not belong to.
- **Plain Python first:** plain data in and out, easy to extend by subclassing and composition; no layout language, no
  data-driven runner, and no segment that names a particular component.

## Settle with the owner before writing
1. **What uses them first?** No host asks for a segment yet. Without a first use this adds an API nobody calls. Claude suggests
   the graph view's own layered layout (part 2 below), which every graph shown today goes through, and leaving the other four
   until something needs them. The other choice is all five at once, as a base for what follows.
2. **Where do they live, and under what names?** Suggested: a package of their own, `graphkit_core/segments/`, that may import
   `model` and nothing else of the core, with an import contract to say so. `Placed`, `Join`, `Link`, `nest`, `turn` and `mirror`
   are the trial's names and become an API here.
3. **More height for clear links?** In the trial 13 linked items took 307 instead of 192. In the graph view that means a smaller
   picture when the whole graph is fitted. Always, on request, or only below some number of links?

## The task
### 1. The common form
What the trial settled, each point because leaving it out failed:
- an item's whole rectangle, not only its corner: nesting, turning and checking all need the size;
- the room the whole takes, and the item that stands for it, if one does;
- headings and frame titles are items like any other;
- a nested shape without a border keeps a named area, or a join to it points at nothing;
- a shape names its own links and the sides they leave and enter by, and gives the points a link passes where it kept room;
- `nest`, `turn` and `mirror` work on any segment whose sizes are still open, and carry frames, areas, joins, links and
  their points along;
- input that does not fit is refused with the item's name.

### 2. Layered flow, and `layered_layout` itself
In the trial, 6 of 18 links ran behind an item they did not belong to; one item seemed to lead to another it had nothing to do
with. The trial wraps `layered_layout` from outside, with a thin stand-in item in each layer a link skips. Decide whether that
belongs inside `layered_layout`. If it does, the function has to return points as well as places, and its present answer has to
stay available: qt-graphkit's `view/sync.py` calls it for every graph shown without a perspective or a placer.

Three traps the trial met:
- **A narrow item beside a wide one.** Its link cut across the wide one. It has to run level to the edge of the layer first.
- **Loops.** With stand-ins added, another link of a loop was taken as the one going back, and the layers no longer agreed.
  The trial decides which links go back beforehand and hands them on turned round.
- **Parts that are not connected** have layers of their own, with widths of their own.

**Not solved, and it matters here:** the graph view passes `aspect`, so its long layers wrap into several columns, and a lane
through a wrapped layer is no promise. Solve it, or say in the function's text that the promise holds only without wrapping.
Links that go back get no room either.

### 3. The other kinds, as far as question 1 says
- **Columns:** all headings share one depth, or the rows of the turned form start raggedly.
- **Boxes:** a frame's inside may be any segment; links that cross a border are listed for a later router.
- **Tree:** the parent half way down its children, or level with the first. At equal gaps it takes exactly the height
  `packed_tree` does. `packed_tree` also puts rich cards first and keeps room for phantoms: it stays as it is.
- **Spine:** groups on one side or both; evenly spaced or as tight as the groups allow; never to scale.

### 4. The record
The next free decision in `../qt-graphkit/docs/decisions.md` (D91 when this was written), marked experimental unless the owner says
otherwise.

## Done when
1. The checks of the trial hold here for every kind taken over: no two items overlap; none lies outside the shape or across a
   frame's border; the same input gives the same answer; turning twice gives the first positions; a nested shape keeps its
   distances; bad input is refused by name.
2. No link runs behind an item it does not belong to, tested on random flows with loops, several parts and mixed sizes. The
   cases left out (wrapped layers, links going back) are tested as far as they are promised, and named.
3. `layered_layout`, called as today, gives the same places as today.
4. The import contract for the new package is in place, and `lint-imports`, `ruff check`, `ruff format --check` and `pytest` pass.
5. qt-graphkit's and qt-graphkit-app's tests pass against this checkout, unchanged.
6. The brief is marked done with `closed_by`, and a closing note says what a qt-graphkit brief would have to do.

**Test data:** made-up items or this repository's own module names. The trial read files of private repositories: do not copy
their content into this one.

## Not in this brief
- Drawing. Bends, curves and stepped links are the host's. NodeGraphQt draws its own pipes; a host brief first looks at what
  it offers for that (its extension points, not a fork).
- Routing of links in general, links crossing a frame's border, and bundled links.
- Replacing `arrange`, `nest_layout`, `packed_tree` or `pose_layout`, or moving their callers.
- The other 30 kinds of shape in the drafts' research, and matching a shape to data by rule.
- Attaching one shape to another at a join point. The points are declared; the trial never used one.
