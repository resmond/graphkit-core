# graphkit-core

The logic, rules, state and stores behind qt-graphkit's hosts, with no UI toolkit (programme
ADR 0006). Decisions are recorded in `../qt-graphkit/docs/decisions.md` (D20 onwards for this
repository). The design it is heading for is in
`../qt-graphkit-vscode/docs/design/core-and-projectors/`.

## Rules for Claude
1. No UI toolkit and no host: never import Qt, qtpy, NodeGraphQt, pyqtgraph, `qt_graphkit` or
   `qt_graphkit_app`. An import-linter contract checks
   this.
2. Logic, rules and policies belong here, not in a host. When a host needs a rule, add a
   function or a message here; never re-implement it in TypeScript or in a widget.
3. Code moves here from the hosts in increments, without copies: the host imports the moved
   module in the same change, and its tests move with it (tests that need a window stay in the
   host).
4. Behaviour does not change during a move; tool names and descriptions stay as they are.
5. `uv run lint-imports`, `uv run ruff check`, `uv run ruff format --check .` and `uv run pytest`
   pass before each commit.
6. Commit with a clear message after each working change.

## Commands the user would run
Don't give the user a command to copy and paste. Ask with the question dialog (AskUserQuestion): say
in plain words what it does, show the exact command, and offer Yes and No (the dialog adds Other). On
Yes, run exactly that with the Bash tool, its output also in `~/claude-logs/<name>.log`; one command
per question. Only what needs the user's own terminal (a sudo password, an interactive login) is
given as text. A refused or blocked command is not tried again another way.
