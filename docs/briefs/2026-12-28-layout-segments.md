---
id: brief-2026-12-28-layout-segments
kind: brief
track: T2
status: done
closed_by: graphkit-core@5e5b64c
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
# Brief: layered flow as the first layout segment, with clear links on request

**Acting repository:** graphkit-core. **Goes first.** A brief in qt-graphkit follows: the graph view offers clear links and draws them
through the points this one returns. It is written when this one is done; nothing in the hosts has to change before that.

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
- **Layered flow comes first,** for the graph view's layered layout. The other four kinds stay in the drafts until something
  needs them.
- **A package of their own:** `graphkit_core/segments/`.
- **Clear links are on request.** Without the request a graph is laid out as it is today, since the lanes cost height (307
  instead of 192 for the trial's 13 linked items).
- **Plain Python first:** plain data in and out, easy to extend by subclassing and composition; no layout language, no
  data-driven runner, and no segment that names a particular component.

## Settle with the owner before writing
**The names that become an API here.** The trial's are `Placed` (the answer), `Join` (where something else may attach), `Link` (a
link, its sides and the points it passes) and `flow`.

## The task
### 1. The package and the common form
`graphkit_core/segments/` may import `model` and nothing else of the core, with an import contract to say so. Take over the form
the segment answers in, as far as layered flow uses it, and leave room for the rest. What the trial settled, each point because
leaving it out failed:
- an item's whole rectangle, not only its corner: nesting, turning and checking all need the size;
- the room the whole takes, and the item that stands for it, if one does;
- a shape names its own links and the sides they leave and enter by, and gives the points a link passes where it kept room;
- input that does not fit is refused with the item's name.

Frames, named areas, `nest`, `turn` and `mirror` come over with the first kind that needs them, not now. Do not build the form so
that they would need another one.

### 2. Layered flow with clear links
In the trial, 6 of 18 links ran behind an item they did not belong to; one item seemed to lead to another it had nothing to do
with. The trial wraps `layered_layout` from outside, with a thin stand-in item in each layer a link skips, and returns the points
the link passes. Asked for without clear links, the segment gives the places `layered_layout` gives.

`layered_layout` keeps its signature's meaning and its answer: qt-graphkit's `view/sync.py` calls it for every graph shown without
a perspective or a placer. Change its inside only if wrapped layers (below) cannot be solved from outside.

Three traps the trial met:
- **A narrow item beside a wide one.** Its link cut across the wide one. It has to run level to the edge of the layer first.
- **Loops.** With stand-ins added, another link of a loop was taken as the one going back, and the layers no longer agreed.
  The trial decides which links go back beforehand and hands them on turned round.
- **Parts that are not connected** have layers of their own, with widths of their own.

**Not solved, and the first use needs it:** a visible graph view passes `aspect`, so its long layers wrap into several columns, and a
lane through a wrapped layer is no promise. Solve it if it can be done plainly. If not, stop and show the owner the choice: clear
links without wrapping, or wrapping without the promise.
Links that go back get no room either.

### 3. The record
The next free decision in `../qt-graphkit/docs/decisions.md` (D91 when this was written), marked experimental unless the owner says
otherwise.

## Done when
1. The checks of the trial that concern layered flow hold here: no two items overlap; no item or link point lies outside the
   shape; the same input gives the same answer; bad input is refused by name.
2. With clear links asked for, no link runs behind an item it does not belong to, tested on random flows with loops, several parts and mixed sizes. The
   cases left out (wrapped layers, links going back) are tested as far as they are promised, and named.
3. `layered_layout`, called as today, gives the same places as today, and so does the segment without the request.
4. The import contract for the new package is in place, and `lint-imports`, `ruff check`, `ruff format --check` and `pytest` pass.
5. qt-graphkit's and qt-graphkit-app's tests pass against this checkout, unchanged.
6. The brief is marked done with `closed_by`, and a closing note says what a qt-graphkit brief would have to do.

**Test data:** made-up items or this repository's own module names. The trial read files of private repositories: do not copy
their content into this one.

## Not in this brief
- Labelled columns, boxes in boxes, the tree and the spine. They stay in the drafts, with what was decided about them above.
- Drawing. Bends, curves and stepped links are the host's. NodeGraphQt draws its own pipes; a host brief first looks at what
  it offers for that (its extension points, not a fork).
- Routing of links in general, links crossing a frame's border, and bundled links.
- Replacing `arrange`, `nest_layout`, `packed_tree` or `pose_layout`, or moving their callers.
- The other 30 kinds of shape in the drafts' research, and matching a shape to data by rule.
- Attaching one shape to another at a join point. The points are declared; the trial never used one.

## Closing note, 2026-12-28
**Done another way than written.** Before any code the owner chose between the lanes above and a second way found while reading how
layers wrap: links run level through the gaps that are there already. It costs at most a gap at the edges instead of a lane per
link, holds where layers wrap and for links going back, and needs nothing changed in `layered_layout`. The price: links that
share a gap lie close together. The owner also kept "on request", and named the types `Shape`, `Join` and `Course`; the function is
`flow`. An item's place is the model's own `Rect`. Recorded as D91.

**What a qt-graphkit brief has to do**
- **Offer the request** in the graph view, and call `flow(..., clear=True)` in `view/sync.py` (`ViewSync._layered`) where it calls
  `layered_layout`, with the same sizes, gaps and `aspect`, the text viewers' extra items included. `Shape` starts at (0, 0) with its
  courses, so the items may stand up to a gap lower or further right than today.
- **Draw a link through its course's points.** Look first at what NodeGraphQt offers for the path of a pipe. Straight pieces between
  the points hide nothing; a curve has to stay close to them, or the promise is lost.
- **Ports.** A course is reckoned from the middle of an item's side. Drawn from a port elsewhere on that side it stays clear too, as
  long as the piece to the first point is straight.
- **Let go of the points when a person moves an item,** or when the layout glides: they belong to the places they were made for.
- **Several links between the same two items** share one course (`flow` counts a link once).
