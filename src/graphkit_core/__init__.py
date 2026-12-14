"""graphkit-core: the logic, rules, state and stores of qt-graphkit's hosts, with no UI toolkit.

Hosts (qt-graphkit-app, the VS Code extension, later FreeCAD and LinuxCNC) render what this
package describes and pass the person's events back (programme ADR 0006, qt-graphkit D20).

- ``model``: the graph model (nodes, edges, ports, types, layout).
- ``sources``: the ``GraphSource`` protocol and its adapters (in-memory, Neo4j, mapping files).
- ``tools``: the tool registry (``ToolSpec``, ``Tools``, ``DirectTools``).
- ``tool_profiles``: which tools each engine is offered.
- ``versioned``: immutable version files (``v<n>-<hex>``).
- ``work_items``: charters, iterations, materials and their tools.
- ``job_builder``: the parts catalog, the job draft and their tools.
- ``viewer``: Markdown pages a model publishes, and their tools.
- ``exhibit``: code shown to look at, point at and comment on (D41): places, page, comments, tools.
- ``rpc``: the editor link (dispatcher, discovery, client, focus, MCP server).
- ``chat``: the chat backend protocol and its events; ``echo``, a backend with no model.
- ``claude_chat``, ``local_llm``: model backends (Claude through the Anthropic API, extra
  ``[claude]``; OpenAI-compatible local servers, with an SSH tunnel).
- ``settings``: per-user choices (``store``) and keys in the keyring (``keys``).
- ``source_config``: the user's sources and local model servers, from ``sources.toml``.
"""
