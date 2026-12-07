"""Tool profiles (no Qt): which tools each chat engine is offered, from one tool registry.

Decision d3 (cadcam-kg research note, topic d), as built:
- **Claude** gets every tool in *author* mode, and in *explore* mode only the tools whose
  effect is ``read`` or ``view`` (it looks and steers the view, and changes no file or store:
  the read-only editor link's rule). The job draft tools are offered only while a work item is
  open in the job builder, as they act on it.
- **Local chat** gets the read and view tools of the graph, work items, parts and materials: at most
  ``LOCAL_LIMIT`` (R15: each tool definition costs about 100 prompt tokens, read at about 87
  tokens/s on the flash model, so the list is kept short). Writing stays with Claude.
- **Echo** (no model) lists what it is given.
- **No engine** gets the user-only groups (``USER_ONLY_GROUPS``: reading files from disk into
  materials). Only the person, acting in an editor over the editor link (D18), uses them.

A backend reads the profile at every request, so a change (opening the builder) applies from
the next request. Changing the tool list changes the prompt's prefix, so the server re-reads
it once: rare enough to be worth the focus.
"""

from __future__ import annotations

from collections.abc import Iterable

from graphkit_core.tools import ToolSpec

CLAUDE, LOCAL, ECHO = "claude", "local", "echo"
EXPLORE_EFFECTS = frozenset({"read", "view"})  # what explore mode and the local chat may do
LOCAL_GROUPS = frozenset({"graph", "work-items", "parts", "materials"})
LOCAL_LIMIT = 12
BUILDER_GROUPS = frozenset({"job-draft"})
USER_ONLY_GROUPS = frozenset({"materials-files"})


def engine_of(backend_name: str) -> str:
    """The engine of a chat backend name: "claude", "llm:<name>" or "echo"."""
    if backend_name.startswith("llm:"):
        return LOCAL
    return ECHO if backend_name == ECHO else CLAUDE


def available(
    spec: ToolSpec, engine: str, builder_open: bool = False, explore: bool = False
) -> bool:
    """Whether ``engine`` is offered ``spec`` now; ``explore``: no tool that writes or runs."""
    if spec.group in USER_ONLY_GROUPS:
        return False
    if spec.group in BUILDER_GROUPS and not builder_open:
        return False
    looks = spec.side_effect in EXPLORE_EFFECTS and not spec.needs_approval
    if engine == LOCAL:
        return spec.group in LOCAL_GROUPS and looks
    return looks or not explore


def profile(
    specs: Iterable[ToolSpec], engine: str, builder_open: bool = False, explore: bool = False
) -> list[str]:
    """The names an engine is offered, in registry order."""
    return [s.name for s in specs if available(s, engine, builder_open, explore)]
