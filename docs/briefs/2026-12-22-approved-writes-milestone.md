---
id: brief-2026-12-22-approved-writes-milestone
kind: brief
track: T2
status: done
closed_by: graphkit-core@969ef11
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

## Notes: the audit (step 1, 2026-12-22, at graphkit-core@8f3ac45)

**Where a call is approved, by initiator** (`rpc/protocol.py` `Dispatcher._call`; the app's chat
`qt_graphkit_app/chat/bridge.py`):

| Initiator | Who | Offered | Approval of a `needs_approval` tool |
|---|---|---|---|
| `user` | the person in an editor (VS Code) | every tool | none (the person acted) |
| `host-agent` | Claude Code through `qt-graphkit-mcp` | Claude's profile (`tool_profiles`); with `--read-only` only `read`/`view` | Claude Code's permission prompt, once; neither the core nor the app asks again |
| `agent` over the core | a model on the editor link | Claude's profile | refused: the core has no window |
| `agent` over the app's link | a model on the editor link | Claude's profile | the app's dialog ("Allow this action?") |
| the app's chat | Claude (or a local model) in the app | Claude's profile; the local chat only reads | the app's dialog, each call |

**The write tools** (effect `write` or `run`), and whether they need approval:

| Tools | Where | Approval |
|---|---|---|
| create_work_item, save_iteration, revise_charter, add_material, annotate_materials, save_part, save_perspective, save_lens, review_result, save_variant_matrix, keep_variant_comparison, run_variants, stop_variant_run | core (and the app's own toolbox) | yes |
| import_material | core | yes; user only (no model is offered it) |
| open_source, save_walk_template, review_near_miss, keep_view | app | yes |
| claim_work_item, release_work_item | core and app | **no**: the marker itself (an advisory lease file) |
| publish_view | core and app | **no**: writes a viewer page |
| exhibit_comment | app | **no**: saves a comment on an exhibit, shown as the model's |
| fill_job_step | core and app | no: effect `view` (changes the open draft in memory; only the person saves) |

**Findings**
1. **No write tool that needs approval is reachable without it**, from any initiator, except `user` (the person) and
   `host-agent` (approved in Claude Code). Four write tools need no approval at all: claim_work_item,
   release_work_item, publish_view, exhibit_comment. A model can call them from the app's chat, over the core as
   `agent`, and from Claude Code without a graphkit prompt.
2. **Claude Code's prompt is the only approval of its writes**, and it can be skipped on the Claude Code side
   (an allow rule for the `graphkit` server's tools, or auto mode): graphkit cannot tell. The app neither shows nor
   logs a Claude Code write; the core logs it only with `--log`. Each written file records `made_with: Claude Code
   (MCP bridge)`.
3. **The marker shows only when the agent claims.** A Claude Code write does not claim or renew a marker by itself.
   The app's chat is told to claim (its system prompt, `qt_graphkit_app/graph_tools.py`); the MCP bridge's
   instructions do not say so. When there is a claim, it shows in the app's work items widget and in VS Code's
   Work Items tree (a ● with who, intent and until), as `Claude Code (MCP bridge) - <session>`.
4. **No test checks all write tools at once.** Approval is tested per path (`test_rpc.py`
   `test_tools_by_initiator_and_approval`, `test_host_agent_is_approved_once_in_its_host`; `test_sidecar.py`
   `test_agents_are_refused_what_needs_approval`), not "every write tool needs approval unless listed".
5. Aside: the app's chat writes work items and materials through its own toolbox, not through the core, so there
   are two writers (both write new immutable versions, so nothing is lost).

## The owner's answers (2026-12-22)

1. **Claude Code's prompt is the approval of a `host-agent` write; the app also shows each such write as it
   happens and keeps a log, without asking again.**
2. **The write journal is later**, not part of this milestone (read back when it is planned, as the sift agreed).

## Closing the gaps (2026-12-22)

The owner also asked (2026-12-22): publish_view and exhibit_comment get `needs_approval`; the bridge's
instructions tell Claude Code to claim the work item it writes to; one test that every write tool needs approval
unless listed (the marker tools).

- graphkit-core@d478237: publish_view and exhibit_comment need approval; the MCP bridge's instructions say to claim
  a work item before writing to it and release it when done; `tests/test_write_approval.py` scans every
  `ToolSpec(...)` in the package and fails on a write tool without approval unless it is listed (claim_work_item,
  release_work_item).
- graphkit-core@969ef11: `agent_writes`: each `host-agent` write to a core tool is kept (the user's state
  directory) and sent to the app as `present.write`; `agent_writes.line` says it in one line.
- qt-graphkit-app brief `brief-2026-12-22-show-agent-writes` (qt-graphkit-app@cc5d2e0): the app shows
  `present.write`, lists the log, and records Claude Code's writes made through its own link.

**Left:** that app brief; then the trial (one write from Claude Code, one from the app's chat, each approved, the
marker showing), and the milestone reported to the owner.

## Tried by the owner (2026-12-22)
Two Claude Code writes, approved in its prompt, showed in the app's status bar and in Agent writes; a write from the app's chat was approved in its dialog; the work item showed who was driving. The app's part: qt-graphkit-app@b5ac32a. Milestone Approved writes reached; recorded in cadcam-kg by the hub.
