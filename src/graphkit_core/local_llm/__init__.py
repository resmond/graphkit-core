"""The Local LLM window's backend (plan: "Queued: chat windows in the app").

For now a chat backend for a local model server, so the Local LLM window starts as the same
chat dock as Claude's. It grows into the runner for GraphRAG operations authored in the Claude
chat (plan items "Operation format" and "Local LLM operation runner"). No Qt: a script can
drive it with ``chat.DirectTools``.
"""

from graphkit_core.local_llm.backend import LocalLLMBackend
from graphkit_core.local_llm.config import LLMConfigError, LocalLLMConfig

__all__ = ["LLMConfigError", "LocalLLMBackend", "LocalLLMConfig"]
