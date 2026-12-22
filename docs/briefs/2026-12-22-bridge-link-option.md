---
id: brief-2026-12-22-bridge-link-option
kind: brief
track: T2
status: done
closed_by: graphkit-core@b5a030c
read_first:
  - src/graphkit_core/rpc/mcp.py
  - src/graphkit_core/rpc/discovery.py
  - ../qt-graphkit-freecad/qt_graphkit_freecad/mcp.py
  - ../qt-graphkit-freecad/docs/decisions/0001-freecad-probe.md
---
# Brief: the MCP bridge for a host that is not a repository (`--link NAME`)

**Asked by:** qt-graphkit-freecad (the FreeCAD probe, decision 0001, commit e38218c). **Acting repository:**
graphkit-core. Not urgent: the probe works without it.

## Why

The FreeCAD probe serves its tools over graphkit-core's editor link (`rpc.server.SocketServer`, discovery name
`qt-graphkit-freecad`). Its MCP side reuses `rpc.mcp.Bridge` instead of a second MCP implementation, but the
bridge assumes a repository with an app and a core. So `qt_graphkit_freecad/mcp.py` subclasses it and:

- passes the discovery directory itself as `directory` (the probe writes that path as its `work_items_dir`,
  so `discovery.for_directory` matches it);
- replaces `self.app` with a `Link` on `qt-graphkit-freecad` and `self.core` with a `Link` on a name nothing
  uses (`start=None`);
- overrides the private `_status` and post-processes `_result` for `initialize` (server name,
  instructions) and `tools/list` (renames `graphkit_status` to `freecad_probe_status`, mapped back in
  `handle`).

That leans on private methods and on the work-items directory meaning "where to find it". The LinuxCNC host
will need the same (its plan reuses this pattern).

## The task

1. A supported way to point the bridge at one link that is not a repository: e.g. `--link NAME` (one
   discovery name, no core, never starts anything, newest instance if several), with the server name,
   instructions and status tool name/text given by the host (arguments, or a small host description).
2. Keep `qt-graphkit-mcp` as it is for repositories.
3. Tests in `tests/` for the new mode (a `SocketServer` under a temporary `XDG_RUNTIME_DIR`, as
   qt-graphkit-freecad's `tests/test_probe_mcp.py` does).

## Done when

qt-graphkit-freecad's `mcp.py` can drop its overrides and become a thin call (its own follow-up, in that
repository). Report the commit to qt-graphkit-freecad.

## Not in this brief

Option (b) of decision 0001 (a Qt `LinkServer` shared through qt-graphkit) and anything FreeCAD-specific.

## Done (2026-12-22, graphkit-core@b5a030c): for qt-graphkit-freecad

`graphkit_core.rpc.mcp.Host` and `Bridge.for_host(host, out, read_only=False)`; on the command line
`qt-graphkit-mcp --link NAME [--server-name] [--instructions] [--status-tool] [--status-text] [--absent]`.
The FreeCAD probe's bridge as a thin call:

```python
HOST = Host(NAME, "freecad-probe", instructions=INSTRUCTIONS,
            read_only_note="This connection is read-only: recompute is not offered.",
            status_tool=STATUS, status_text=STATUS_TEXT,
            absent="No FreeCAD with the agent probe on: in FreeCAD, Tools > Agent probe (Graphkit).",
            label="freecad", hello_keys=("pid", "freecad"))
Bridge.for_host(HOST, sys.stdout, args.read_only).serve(sys.stdin)
```

The probe no longer needs to write the discovery directory as its `work_items_dir`: the link takes the newest
process under `NAME` whatever it writes there. Its present subclass keeps working until it is changed.
