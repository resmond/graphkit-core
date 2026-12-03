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
| `rpc` | The editor link (D18): the JSON-RPC dispatcher, discovery files, a client, the editor focus, and `qt-graphkit-mcp` (the MCP server for Claude Code) |

Still to move, in increments, without copies:
- the Qt-free parts of the chat backends and settings;
- qt-graphkit's `model` and `sources`.

## Use

```python
from pathlib import Path

from graphkit_core.tools import DirectTools
from graphkit_core.work_items import WorkItemStore, work_item_tools

store = WorkItemStore(Path(".work-items"))
tools = DirectTools(work_item_tools(store))
print(tools.call("list_work_items", {}))
```

## Development

```
uv sync
uv run lint-imports && uv run ruff check && uv run ruff format --check . && uv run pytest
```

License: LGPL-2.1-or-later.
