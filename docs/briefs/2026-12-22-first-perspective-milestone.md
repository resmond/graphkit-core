---
id: brief-2026-12-22-first-perspective-milestone
kind: brief
track: T2
status: done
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

## Notes: the check (step 1, 2026-12-22)

The test bed (qt-graphkit `docs/perspectives.md` section 6): `class_callers` for `App::DocumentObject`; its
perspective is qt-graphkit-app's `examples/perspectives/type-use-and-calls.toml` (150 nodes, 403 edges on today's
graph; resolved in the core, log `~/claude-logs/first-perspective-check.log`).

| Part of the definition | Built? |
|---|---|
| a perspective with a name | yes: the example file, `name = "type-use-and-calls"` |
| saved | **no**: the app's store (`~/src/FreeCAD/.work-items/perspectives`, also the core's and VS Code's) does not exist yet; nothing has been saved |
| node forms | yes: card (focus), name, dot (background) |
| interest tiers and depth | **only with the class selected**: the focus is the selection; opened with nothing selected all 150 nodes are context, one form, depth 0.5. `focus = "{target}"` did not work: the language took node ids only, and the target is a class name |
| a model changes it in conversation and saves it | built and tested with a fake view (`use_perspective` saved, `change_perspective`, `save_perspective` approved; `tests/test_perspective_tools.py`); over Claude Code, `save_perspective` is the core's and saves what the app last reported. Not yet done for real: the trial |

**The owner's answer (2026-12-22):** a focus may be a name. graphkit-core@1af28dc: a focus entry that is no node id
means the nodes whose label is exactly it. With `focus = ["{target}"]` the test bed opens with 1 focus (card,
depth 0), 147 context (name, 0.5) and 2 background (dot, 1.0), no selection needed.

**Left:** the trial. Its first step saves the test bed (with the focus on the target) under a name; the second
changes it in conversation and saves again; the saved file is reopened.

## Reached (2026-12-25)

The owner did the trial in the app, led by a guide script (graphkit-core@326206f, qt-graphkit@5dbc4f5,
qt-graphkit-app@f2eb12f): saved `class-and-callers` (the `class_callers` query on `PartDesign::Feature`), asked
the chat for its callers as faded names, approved the save, and reopened it with the change. The tools are
proven, not the view: its edges need filtering and joining before it is useful, which is work of its own.
