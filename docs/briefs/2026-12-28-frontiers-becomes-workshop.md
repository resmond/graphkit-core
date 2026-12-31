---
id: brief-2026-12-28-frontiers-becomes-workshop
kind: brief
track: T2
status: in-progress
read_first:
  - CLAUDE.md
  - ~/projects/cadcam-kg/build/docs/glossary.md
  - ~/projects/cadcam-kg/docs/decisions/0008-prototyping-route.md
  - src/graphkit_core/projection/app_sections.py
  - src/graphkit_core/projection/sections.py
  - tests/test_app_sections.py
---
# Brief: the Explorer's section Frontiers becomes Workshop

**Acting repository:** graphkit-core. **Goes first.** Two short briefs of the same name follow, each in its own repository: qt-graphkit (its
glossary, one docstring, a decision entry) and qt-graphkit-app (the module `frontiers.py`, its callers, the README, a
settings text, tests). This brief leaves both hosts working without any change to them.

## Why
On 2026-12-28 the owner took the word Frontier back for a larger meaning: work at the leading edge, ours or others'
(cadcam-kg glossary, set Maturity). The place where experiments live, and the Explorer's section that gathers unfinished
work, are now called **Workshop** (cadcam-kg glossary, Prototyping route; ADR 0008's note of 2026-12-28). The section was
called Backstage until 2026-12-25 and Frontiers since (qt-graphkit D82).

This is a rename only. What the section does, what it lists and how it answers a click do not change.

## What to change here
All of it is in `projection/app_sections.py`, `projection/sections.py` and `tests/test_app_sections.py`.

| Today | Becomes |
|---|---|
| the section's title `"Frontiers"` | `"Workshop"` |
| `FRONTIERS = "frontiers"` (the section's key) | `WORKSHOP = "workshop"` |
| class `Frontier` (one line of the section) | `WorkshopPiece` |
| `frontier_rows` | `workshop_rows` |
| `Sections(frontiers=...)` and `self.frontiers` | `workshop=...` and `self.workshop` |
| acts `open-frontier`, `choose-frontier` | `open-workshop`, `choose-workshop` |
| row names `frontier:<key>` and ids `frontiers\|<key>` | `workshop:<key>`, `workshop\|<key>` |
| docstrings and comments that say Frontiers | Workshop |

If a better name than `WorkshopPiece` is already in use for "a piece of unfinished work" in this repository, use it and
say so in the closing note.

## What to leave alone
- **`frontier` as a local variable in a graph walk** (`sources/neo4j.py`, `live/rules.py`, `working/derive.py`,
  `perspective/resolve.py`). That is the ordinary word for the edge of a breadth-first search and has nothing to do
  with the section.
- **Closed briefs and dated decision entries.** History keeps the word it was written with.

## Keeping the hosts working until they follow
The hosts import `Frontier`, `FRONTIERS` and `frontier_rows`, pass `frontiers=`, and send and answer the two old acts.
Until their briefs are done:
- the old names stay importable as plain aliases of the new ones, each with a one-line comment naming this brief;
- `Sections` accepts `frontiers=` as well as `workshop=`;
- nothing here emits the old act names, but find out first whether the acts are produced here or only answered in the
  hosts, and whether a guide script, a saved journey or a test in the hosts names `open-frontier`, `choose-frontier` or a
  row `frontier:<key>`. If one does, emit the old act names until the hosts follow and say so in the closing note; the
  aim is that neither host's tests change result because of this brief.

The aliases are removed by the qt-graphkit-app brief's last step, not here.

## Saved state
The set of unfolded sections holds the key `"frontiers"`. Find where a host saves that set (if it does). If it is saved,
a saved `"frontiers"` is read as `"workshop"`, so a person's unfolded section stays unfolded; write only the new key.
If it is never saved, say so in the closing note and do nothing.

## Done when
1. The section's title reads Workshop and the names in the table are changed, with tests renamed to match.
2. A test shows each old name still works (import, `frontiers=`, and a saved `"frontiers"` if state is saved).
3. This repository's tests, lint, format check and import contracts pass.
4. qt-graphkit's and qt-graphkit-app's tests pass unchanged against this checkout. Run them; do not edit those
   repositories.
5. A decision entry in the place this repository records them, short: the rename, the aliases, and when they go.
6. The brief is marked done with `closed_by`, and a closing note lists what the two follower briefs must do, by file.

## Not in this brief
- The hosts' own renames (the two followers).
- Any use of the word Frontier in its new meaning. Nothing in the code needs it yet.
