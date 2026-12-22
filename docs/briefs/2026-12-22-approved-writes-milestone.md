---
id: brief-2026-12-22-approved-writes-milestone
kind: brief
track: T2
status: open
read_first:
  - src/graphkit_core/rpc/protocol.py
  - src/graphkit_core/rpc/mcp.py
  - src/graphkit_core/tool_profiles.py
  - src/graphkit_core/work_items/driving.py
  - src/graphkit_core/sidecar.py
---
# Brief: Approved writes - check what is built against the milestone, close the gap

**Acting repository:** graphkit-core (the app's side, if any, in qt-graphkit-app, named below). Milestone
**Approved writes** (planned): "Agents write through MCP, each write approved in the app, with a marker showing
who is driving." Step H3 of the headless-core plan, moved from the app to the core by ADR 0006.

## Where it stands (2026-12-22)

Much looks built already:
- 17 tools carry `needs_approval=True` (work items, job builder, walks, lenses, variants, perspectives...).
- `rpc/protocol.py`: an `agent` call gets the app's approval dialog for such tools; a `host-agent` call (Claude
  Code through the `rpc.mcp` bridge) is approved once, in Claude Code's permission prompt.
- `work_items/driving.py`: the who-is-driving lease; qt-graphkit-app's work items widget shows it.

The milestone's words say "approved in the app"; the programme's decision (Claude Code's prompt is a real
approval, ADR 0006) says a write from Claude Code is approved there. Which one the milestone means is the owner's
call (below).

## The task

1. Audit: for each write tool, which initiators can call it and where the approval happens; does a Claude Code
   write show who is driving; is any write tool reachable without approval. A short table, in the brief's notes.
2. Ask the owner: is the milestone met by Claude Code's prompt for `host-agent` writes, or must the app also show
   (or log) them? And is the write journal (headless-core plan, added 2026-12-11: batch approval, a lane per
   driver) part of this milestone or later?
3. Close only the gaps the owner's answers leave; app changes go to a qt-graphkit-app brief, written here.
4. Tests for every write path's approval (a test fails if a write tool bypasses it).

## Done when

- The audit table and the owner's answers are in this brief.
- An agent write has been made once from Claude Code and once from the app's chat, each approved, with the
  marker showing; the milestone is reported reached to the owner (with the commit), for the hub session to record in cadcam-kg.
