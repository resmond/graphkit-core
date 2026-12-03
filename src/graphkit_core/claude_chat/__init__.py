"""The Claude chat window's backend (plan: "Queued: chat windows in the app").

``ClaudeBackend`` implements ``chat.ChatBackend`` over the Anthropic Messages API. It needs no Qt,
so a script can drive it with ``chat.DirectTools``; the app puts it in the shared ``ChatWidget``.
"""

from graphkit_core.claude_chat.backend import DEFAULT_MODEL, ClaudeBackend, echo_content

__all__ = ["DEFAULT_MODEL", "ClaudeBackend", "echo_content"]
