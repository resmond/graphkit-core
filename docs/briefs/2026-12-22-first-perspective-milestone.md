---
id: brief-2026-12-22-first-perspective-milestone
kind: brief
track: T2
status: open
read_first:
  - src/graphkit_core/perspective/store.py
  - src/graphkit_core/perspective/write.py
  - src/graphkit_core/projection/perspectives.py
  - docs/briefs/2026-12-22-approved-writes-milestone.md
---
# Brief: First perspective - the milestone, tried in conversation

**Acting repository:** graphkit-core (with qt-graphkit and qt-graphkit-app, which show it). Milestone **First
perspective** (planned): "A saved, named perspective shows the test bed with node forms, interest tiers and depth,
and a model changed it in conversation and saved the result." Comes after **Approved writes** (saving is a write):
start once that brief is done.

## Where it stands (2026-12-22)

The perspectives work (cadcam-kg roadmap item 18, decision D25) has steps 1-5 done: forms, interest tiers and
depth, the store, `save_perspective` (approved), and the VS Code Perspectives view (qt-graphkit-vscode 0.0.12).

## The task

1. Check the definition, part by part, against what is built, on the test bed: a named perspective with node
   forms, interest tiers and depth. Say what is missing.
2. Close what is missing (in the repository that owns it; a brief there if it is not this one).
3. The trial, with the owner: in the app's chat or from Claude Code, a model changes a saved perspective in
   conversation and saves it (approved); the saved file is reopened and shows the change.

## Done when

- The trial has been done once by the owner; the milestone is reported reached to the owner (with the commit), for the hub session to record in cadcam-kg.
