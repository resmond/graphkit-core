---
id: brief-2026-12-21-working-graph-engine-second-slice
kind: brief
track: T2
status: done
closed_by: graphkit-core@754ec31
read_first:
  - src/graphkit_core/working/__init__.py
  - src/graphkit_core/working/answer.py
  - src/graphkit_core/working/derive.py
  - docs/briefs/2026-12-21-working-graph-engine-first-slice.md
  - src/graphkit_core/schema/walk.py
  - src/graphkit_core/live/rules.py
---
# Brief: the working-graph engine, second slice (a module and its folders)

**Acting repository:** graphkit-core. **Second of two.** The first is **brief-2026-12-21-question-hangs-together** in
codegraph (`docs/briefs/`): the question as data, each step naming its part of the answer, and PartDesign recorded.
Until it is done, points 1 to 3 can start on small hand-made rows. The app does not change in this slice.

## The goal

> *Does a module hang together the way its folders say?*

Groupings worked out **here**, from facts, two ways, and compared with the folders and with each other. This is the
first **candidate lens**: a way of looking, kept with its rule and the revision it was worked out on, never written back
as a fact.

## What it found by hand (PartDesign, FreeCAD `d24e6c55fc`, today's server clusters)

- **The folders say App and Gui; the links say feature families.** All 7 of PartDesign's clusters with C++ in them
  take in both folders: sketch-based features with their task panels (`FeatureSketchBased`, `TaskSketchBasedParameters`), transformed
  ones (`FeatureTransformed`, `ViewProviderTransformed`), dress-ups (`FeatureDressUp`, `TaskDressUpParameters`), and so
  on.
- **The Python subfolders agree with the links:** `WizardShaft` is one cluster, and `fcgear` with `fcsprocket` and the
  two features that use them is another.
- The module's stability is 0.64 (another seed keeps 64% of the pairs): its groups are soft. Part's is 0.94.

No single query shows the first point; it needs the folders, the groups and the comparison together.

## To build

1. **Read each step's part from the question** (`part` in codegraph's form) and drop `Reading`'s step names, for both
   questions. Requirement 13.
2. **Two derivations, each a grouping:**
   - *by links*: units weighed by the kinds of link between them, grouped as `cg-structure` does (Louvain, same
     weights, same seed), so it can be checked against the server's clusters;
   - *by change*: units grouped by the commits they share.
   A grouping is derived: membership edges that name their rule, its settings and the edges they rest on.
3. **The comparison:** for each folder, the groups it falls into; for each group, the folders it spans; and one number
   per pair of the three (folders, links, change): the share of pairs that one puts together and the other does too, as
   the structure plan measured it.
4. **The answer, in parts:** where they agree, where the folders split what belongs together, where a folder holds
   things that do not, how soft the grouping is, and not seen. Every item can say why it is there.
5. **The candidate lens, saved:** its rule, settings and revision written to a file (YAML); read back, it is rebuilt from
   the facts and says when the graph it was made on is not the one loaded. Requirement 3.
6. **A note on the step vocabularies:** after this slice, what codegraph's steps, `Walk`, the live rules and the wisdom
   draft's steps share, and what one vocabulary would need. Requirement 5 says converge once a second question shows
   it: this is that question.

**Not in this slice:** a window or a view, removing the server's clusters (a codegraph brief, after this), the engine
choosing its own steps, Rust.

## Watch for

- **Groups have no stable names.** Compare by members; name a group by its most used units, as `Cluster.top` does.
- **The seed matters where stability is low:** run several seeds and say how much of the answer holds.
- **The graph reloads nightly:** test from the recording; keep live runs as shape checks (requirement 11).
- **Reuse before adding:** `Graph` for membership, derived edges for groups, `why` for explanations.

## For the owner to decide, at the start

1. **The second grouping.** Proposed: *by change* (shared commits), since it is a different kind of evidence from the
   links. The alternative: links again, by another algorithm.
2. **Clustering in the core.** Proposed: `networkx` (pure Python, what `cg-structure` uses, so the two can be compared
   exactly), as an optional extra like `neo4j`. The alternative: a small algorithm of our own, no new dependency.
3. **The server's clusters.** Proposed: leave them until this slice shows the engine reproduces them; then decide in
   codegraph whether they go or stay as an accepted lens.
4. **The first module:** PartDesign, from its recording; live, Part (stable) and one of the soft ones (Gui or TechDraw).

## Done when

- From the recording, PartDesign's answer shows the App/Gui folders cut by feature families, and the Python subfolders
  agreeing, with the three agreement numbers.
- The grouping by links matches the server's clusters for the same seed, or the difference is explained.
- It answers live for Part and one soft module, and says how much holds across seeds.
- A saved candidate lens rebuilds, and says when it is stale.
- Both questions read their parts from the form.
- This repository's checks pass, and the owner has read one answer and found it useful.

## Outcome

- The grouping by links reproduces the server's clusters exactly: PartDesign 9 groups (stability 0.64), Part 11 (0.94),
  Gui 10 (0.52). The grouping by shared commits gives PartDesign 6 groups (0.90).
- PartDesign: 8 of the 9 link groups span App and Gui (feature families); shared commits follow the folders instead
  (78% of changed-together pairs share a folder, 54% of linked pairs).
- Gui answers live only with a null-safe `history` step; the fix is in codegraph's
  brief-2026-12-21-history-step-null-date. Until then the live Gui test is marked as an expected failure.
- Step vocabularies (requirement 5): `docs/notes/2026-12-21-step-vocabularies.md`; its proposal is not yet agreed.
