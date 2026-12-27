# graphkit-core

The logic, rules, state and stores behind qt-graphkit's hosts, with no UI toolkit.

Hosts render what this package describes and pass the person's events back:
- qt-graphkit-app (Qt);
- the VS Code extension (qt-graphkit-vscode);
- later, FreeCAD and LinuxCNC.

A rule lives here once, rather than once per host. Background:
- qt-graphkit `docs/decisions.md` D20;
- the design proposal in qt-graphkit-vscode `docs/design/core-and-projectors/`.

## What is here

| Module | Holds |
|---|---|
| `tools` | The tool registry: `ToolSpec`, `Tools`, `DirectTools`, `check_args`, `grouped` |
| `tool_profiles` | Which tools each engine (Claude, local models, echo) is offered |
| `versioned` | Immutable version files, named `v<n>-<hex>` |
| `work_items` | Work items, each a charter and its iterations, plus materials (with provenance) and their tools |
| `job_builder` | The parts catalog, the job draft and its eight steps, `save_job`, and their tools |
| `viewer` | Markdown pages that a model publishes, and `publish_view` / `read_view` |
| `chat`, `claude_chat`, `local_llm` | The chat backend protocol, echo, and the model backends: Claude (extra `[claude]`) and OpenAI-compatible local servers |
| `settings`, `source_config` | Per-user choices and keyring keys; the user's sources and model servers (`sources.toml`); plug-ins add source kinds with `register_kind` |
| `model`, `sources` | The graph model, and the `GraphSource` protocol with its adapters (in-memory, Neo4j through a mapping file; extra `[neo4j]`) |
| `exhibit` | Exhibits: code shown to look at, point at and comment on, never changed. Places (`lines=12-15`), the page, shades, versions compared, comments kept apart, and the `exhibit_*` tools |
| `stage`, `presence`, `space`, `fold` | Rules for a window, provisional: whose stage it is and the way back (D47), how much of itself a panel shows (D48), who gets how much room (D43), lists that fold (D46) |
| `components` | Components described in one set of words, and the engine that arranges them (D88): the `describes` block of an MWidget spec, the levels of showing, values that know who set them, events in one shape, the situation, operations that name no component |
| `sequence` | Proposed: steps with one cursor, as a strip and a presenter's window show them; guide scripts, presented or run as a test (D49) |
| `rpc` | The editor link (D18): the JSON-RPC dispatcher, discovery files, a client, the editor focus, and `qt-graphkit-mcp` (the MCP server for Claude Code; `--read-only` offers only the tools that read or change the view) |

Moved from qt-graphkit-app and qt-graphkit in five increments (D20). Users: qt-graphkit and
qt-graphkit-app, qt-graphkit-freecad (model and sources) and qt-graphkit-linuxcnc (its HAL
source needs only this package).

## Use

```python
from pathlib import Path

from graphkit_core.tools import DirectTools
from graphkit_core.work_items import WorkItemStore, work_item_tools

store = WorkItemStore(Path(".work-items"))
tools = DirectTools(work_item_tools(store))
print(tools.call("list_work_items", {}))
```

## Running it as a sidecar

```
graphkit-core --directory ~/src/FreeCAD      # prints {"pid", "socket", "work_items_dir", ...}
```

One process per repository serves the core's tools over the editor link's protocol, on a local
socket found through `$XDG_RUNTIME_DIR/graphkit-core/<pid>.json`. A second start finds the first
and exits. It stops 10 s after its last client leaves (`--idle`), or when no client arrives within
60 s (`--wait`); `--stay` keeps it running. See `graphkit_core/sidecar.py`.

## Development

```
uv sync
uv run lint-imports && uv run ruff check && uv run ruff format --check . && uv run pytest
```

License: LGPL-2.1-or-later.
