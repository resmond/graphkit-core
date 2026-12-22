---
id: brief-2026-12-22-locate-editor-positions
kind: brief
track: T2
status: done
closed_by: graphkit-core@a08a408
read_first:
  - src/graphkit_core/sidecar.py
  - src/graphkit_core/presenter.py
  - src/graphkit_core/node_text.py
  - src/graphkit_core/source_config.py
  - ../qt-graphkit-vscode/docs/briefs/2026-12-22-vscode-trees-reveal-and-open.md
---
# Brief: Locate - which node an editor position means, and where a node's text is

**Acting repository:** graphkit-core. Asked by qt-graphkit-vscode's brief
`brief-2026-12-22-vscode-trees-reveal-and-open` (milestone **VS Code trees**: "steers the app (reveal, open)"),
which waits for this one. The rule is Python here (ADR 0006); the extension only sends the position and opens what
it is told.

## Where it stands (2026-12-22)

- The sidecar has no method that turns a file and line into graph nodes, nor one that gives a node's location to
  an editor. Graph tools stay with qt-graphkit-app; `present.*` to the app are notifications (no answer comes back).
- `node_text.SourceText.source(node)` already gives a node's `SourceRange` (project, file, first, last, revision)
  from the source mapping's text fields (`SourceFields`: types, `file`, `line`, `end`, `project`, `whole`), and
  `source_config` knows each project's checkout.
- `present.select` selects and frames nodes in the app; `events.selection` brings the app's selection back.
- The `reveal` tool (D66, group `revelation`) shows code in a renderer pane: a different thing, not reused here.

## The task

1. **Reveal in graph** - a method for editors, e.g. `locate.at` {path, line}: `path` as the editor has it
   (absolute; the core makes it relative to the checkout of the project it belongs to). The core finds the
   node or nodes whose text range holds that line, by a rule kept here: same file, `line <= l <= end`, only the
   mapping's text-bearing types, the innermost range wins (ties: all of them); `whole` types (a file, a module)
   only when nothing narrower holds the line. Then `present.select` for them when the app is open. Answer
   `{nodes: [{id, label, type}], shown: bool, message}`; no node there: an empty list and a message saying so,
   never the nearest one.
   How the candidates are fetched (ask the app with a request that answers, or read the source from the core) is
   this repository's choice; credentials never go to the editor either way.
2. **Open in editor** - from a node: a method, e.g. `locate.source` {node}, answering the absolute path in the
   checkout, `line`, `end`, and whether the graph's revision differs from the working copy (the lines may have
   moved; say so rather than adjust). And a notification to editor clients, e.g. `editor.open` {path, line, end},
   sent when the person asks for it from the app (the app's menu item is qt-graphkit-app's part: a brief there
   after this one) or from a tree row whose node has a location (an action on the row, drawn from the core's
   rows like any other).
3. Tests with a fixture graph: nested ranges (method in class in file), a line between symbols (no node), a path
   outside every checkout, two projects.
4. The sidecar docstring and `session.state` (or the hello) say these methods are offered, so an editor can tell
   an older core.

## Done when

- Both methods and the notification are in, tested, and documented in the sidecar docstring.
- Reported back to qt-graphkit-vscode's brief (method names and answer shapes), which then calls them.

## Not in this brief

The app's "Open in editor" menu item (qt-graphkit-app), the extension's commands (qt-graphkit-vscode). No upstream
code is touched (NodeGraphQt stays as it is).

## Done (2026-12-22, graphkit-core@a08a408): for qt-graphkit-vscode's brief

The rule is `graphkit_core.locate`; the methods are on the sidecar (its docstring, "Locate"). The core reads
the candidates from the source itself (the config's sources with `checkouts`, opened in the core with the
config's own credentials); the source the app shows is tried first. The hello's `methods` and
`notifications` say a core has them.

- `locate.at` {path (absolute), line, source?} -> `{nodes: [{id, label, type}], source, shown, message}`;
  no node there: `nodes: []` and a message; outside every checkout: the same, saying so.
- `locate.source` {node, source?} -> `{path, line, end, revision, moved, message}` (`end` 0: the whole file;
  `moved`: true, false, or null when it cannot be told), or only `{message}` when there is no place.
- `locate.open` {node, source?}: as `locate.source`, and every client gets the notification
  `editor.open` {path, line, end, revision, moved, message}; so does the app's `events.open` {id} (its menu item:
  qt-graphkit-app's part).
- Tree rows: no panel's rows stand for a graph node yet, so no row offers "open in editor"; a panel that gets
  such rows adds the action and calls the same `open_in_editor`.
