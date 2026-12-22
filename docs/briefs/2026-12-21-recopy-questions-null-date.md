---
id: brief-2026-12-21-recopy-questions-null-date
kind: brief
track: T2
status: done
closed_by: graphkit-core@234f521
read_first:
  - tests/fixtures/working/change-execute.toml
  - tests/fixtures/working/hangs-together.toml
  - tests/test_working.py
  - tests/test_working_folders.py
---
# Brief: copy codegraph's two questions again, now that the history step is null-safe

**Acting repository:** graphkit-core. Small; nothing waits on another repository. codegraph's side is done
(**brief-2026-12-21-history-step-null-date**, closed by `codegraph@ac382c7`, pushed).

## What changed in codegraph

The `history` step of both questions in steps (`questions/in-steps/change-execute.toml` and
`hangs-together.toml`) turned a file's last commit time into a date, and Neo4j refused the whole query when a
file had none (`File.last` null). That is why the live Gui test here is marked as an expected failure. The step
now returns `last = null` for such a file:

```cypher
CASE WHEN f.last IS NULL THEN null
     ELSE toString(date(datetime({epochSeconds: toInteger(f.last)}))) END AS last
```

Also in the same commit, and to be carried over with the copies:

- Each `history` step has a second limit: "A file the history pass does not read (FreeCAD: everything under
  tests/, generated files, .inl and headers with no suffix) has no commits and no date."
- `hangs-together.toml` has a third example, `{ module = "Mod/Robot" }`, a module with such files.

Nothing else in either file changed; the recordings in codegraph's `questions/in-steps/recorded/` did not change.

## The task

1. Copy both files again from codegraph (`questions/in-steps/`, at `ac382c7` or later) into
   `tests/fixtures/working/`, keeping whatever header the fixtures carry, and update the codegraph commit named
   in the docstrings of `tests/test_working.py` and `tests/test_working_folders.py`. The recorded rows stay as
   they are.
2. Drop the `xfail` mark on `Gui` in `test_live_modules_keep_their_shape` (`tests/test_working_folders.py`).
   Consider adding `Mod/Robot` beside it, as the small live case with null dates.
3. Check that the engine takes a null `last` without fault wherever the answer reads it (sorting, "last changed"
   wording, the derive step): a null is "no date", not a fault, and not today.
4. Check that the extra limit lines show where limits are listed (`answer.py`, `compile.py` `limits`) and that no
   test counts them.

## Done when

- The fixtures match codegraph's files.
- The tests pass, and the live tests, run against the graph, pass for `Mod/Part`, `Gui` (no `xfail`) and
  `Mod/Robot` if it was added.

## Not in this brief

Why those files have no history (FreeCAD's `tests/` is outside the git pass; `.c`, `.inl` and suffixless files
are not read) is a codegraph gap, recorded in its `docs/graph-gaps.md`. When that is fixed, more files will have
a date; nothing here should depend on which ones do.
