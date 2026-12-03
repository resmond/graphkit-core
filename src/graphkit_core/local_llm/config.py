"""``LocalLLMConfig``: where a local model server is and how to talk to it (no Qt).

One ``[llm.<name>]`` table per model in the app's local config file (see ``sources.py``)::

    [llm.local]
    url = "http://127.0.0.1:8080/v1"   # an OpenAI-compatible server: llama.cpp, vLLM, ...
    model = "local"                    # sent as "model" (llama.cpp serves one and ignores it)
    tools = true                       # offer the graph tools (the server must support them)
    timeout = 900                      # seconds to wait for a token; prompt processing can be slow
    max_tokens = 8192                  # per reply (optional; default: the server's)
    # api_key_command = "pass show llm" # prints a bearer token, read when a request is sent

A server that listens only on its own machine is reached through an ssh tunnel the app opens
when the model is first used (``local_llm.tunnel``); ``url`` is then the address as seen from
the ssh destination::

    [llm.remote]
    url = "http://127.0.0.1:8080/v1"
    ssh_tunnel = "user@gpu-box.local"  # ssh destination (keys or an agent; no password prompt)
    # ssh_command = "ssh -F ~/.ssh/other_config"   # optional
    # context_tokens = 32768           # default: the server's (llama.cpp /props), else no trim

A key in the file itself is refused, as passwords are for Neo4j sources.
"""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

KNOWN_KEYS = {
    "url",
    "model",
    "tools",
    "timeout",
    "max_tokens",
    "api_key_command",
    "title",
    "ssh_tunnel",
    "ssh_command",
    "context_tokens",
}


class LLMConfigError(ValueError):
    pass


@dataclass(frozen=True)
class LocalLLMConfig:
    name: str
    url: str
    model: str = "local"
    tools: bool = True
    timeout: float = 900.0
    max_tokens: int | None = None
    api_key_command: str | None = None
    title: str = ""
    ssh_tunnel: str | None = None  # ssh destination; url is then as seen from there
    ssh_command: str = "ssh"
    context_tokens: int | None = None  # the server's context size, if /props cannot tell

    @classmethod
    def from_mapping(cls, name: str, cfg: Mapping[str, Any]) -> LocalLLMConfig:
        where = f"[llm.{name}]"
        if "api_key" in cfg:
            raise LLMConfigError(f"{where}: no keys in the config; use api_key_command")
        unknown = sorted(set(cfg) - KNOWN_KEYS)
        if unknown:
            raise LLMConfigError(f"{where}: unknown keys {unknown} (known: {sorted(KNOWN_KEYS)})")
        url = cfg.get("url")
        if not url:
            raise LLMConfigError(f"{where}: url is required")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise LLMConfigError(f"{where}: url must be http(s)://host[:port]/path, got {url!r}")
        max_tokens = cfg.get("max_tokens")
        context_tokens = cfg.get("context_tokens")
        if cfg.get("ssh_tunnel") and parts.scheme != "http":
            raise LLMConfigError(
                f"{where}: with ssh_tunnel, url must be http:// (the tunnel is local)"
            )
        return cls(
            name=name,
            url=url.rstrip("/"),
            model=str(cfg.get("model", "local")),
            tools=bool(cfg.get("tools", True)),
            timeout=float(cfg.get("timeout", 900)),
            max_tokens=int(max_tokens) if max_tokens is not None else None,
            api_key_command=cfg.get("api_key_command"),
            title=str(cfg.get("title", "")),
            ssh_tunnel=cfg.get("ssh_tunnel") or None,
            ssh_command=str(cfg.get("ssh_command", "ssh")),
            context_tokens=int(context_tokens) if context_tokens is not None else None,
        )

    def to_mapping(self) -> dict[str, Any]:
        """The ``[llm.<name>]`` table for this config: the keys that differ from the defaults
        (``from_mapping`` reads it back to an equal config)."""
        defaults = LocalLLMConfig(self.name, self.url)
        out: dict[str, Any] = {"url": self.url}
        for key in sorted(KNOWN_KEYS - {"url"}):
            value = getattr(self, key)
            if value != getattr(defaults, key) and value is not None:
                out[key] = value
        return out

    def api_key(self) -> str | None:
        """The bearer token, from ``api_key_command`` when a request is sent (never stored)."""
        if not self.api_key_command:
            return None
        out = subprocess.run(
            shlex.split(self.api_key_command),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return out.stdout.strip() or None
