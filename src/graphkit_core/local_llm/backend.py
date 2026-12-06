"""``LocalLLMBackend``: a ``ChatBackend`` for a local model server (OpenAI-compatible API).

Talks to ``<url>/chat/completions`` with ``stream: true`` over the standard library's
``http.client`` (no SDK): llama.cpp's server, vLLM, LM Studio and others offer this API. Tool
calls use the API's ``tools`` / ``tool_calls`` form; the server must support them (llama.cpp:
a model whose chat template has tools, run with ``--jinja``), else set ``tools = false``.

The reply's text streams as it comes. A thinking model's reasoning (``reasoning_content``) is
not shown, only a "(thinking...)" line, and is not sent back. Sampling is left to the server
(its command line follows the model card). Stop works while the server is still reading the
prompt: a watcher thread shuts the socket, so the worker does not wait for the next token.

Before each request, where the server tells (llama.cpp's ``/slots`` and ``/props``; other servers
are simply not asked):

- the backend waits while the server's request slots are all busy (e.g. an unattended analysis
  job on a one-slot server), with a "(server busy...)" line; Stop works while it waits;
- the conversation is kept within about 3/4 of the server's context: the oldest whole exchanges
  (a prompt and everything up to the next) are dropped first, with a "(trimmed ...)" line.

With ``ssh_tunnel`` set, the backend opens an ssh tunnel when it is first used and closes it in
``close()`` (the chat session calls it when the window closes or the backend is replaced).

The conversation stays valid after a failure or a stop: a failed prompt is taken out, and every
tool call the model made is answered before the next request.
"""

from __future__ import annotations

import http.client
import json
import socket
import threading
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlsplit

from graphkit_core.chat.backend import ChatEvent, Failed, Finished, Notice, TextDelta
from graphkit_core.local_llm.config import LocalLLMConfig
from graphkit_core.local_llm.tunnel import SshTunnel, TunnelError
from graphkit_core.tools import Tools, ToolSpec

MAX_TOOL_ROUNDS = 25
CONTEXT_SHARE = 0.75  # of the server's context, for the conversation (the rest: the reply)
CHARS_PER_TOKEN = 3.0  # a deliberately low estimate, so trimming starts early rather than late
SLOT_POLL = 2.0  # seconds between checks while the server is busy
SYSTEM = "You are an assistant inside a desktop app. Use the tools offered when they help."


class LocalLLMError(Exception):
    pass


class Stopped(Exception):
    pass


def tool_param(spec: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": dict(spec.current_schema()),
        },
    }


class LocalLLMBackend:
    def __init__(
        self,
        config: LocalLLMConfig,
        system: str = SYSTEM,
        api_key: Callable[[], str | None] | None = None,
    ) -> None:
        """``api_key``: the bearer token, read when a request is sent, for a host that keeps it
        (the app: the user's keyring); ``config.api_key_command`` comes first when set."""
        self.config = config
        self._api_key = api_key
        self.system = system
        self.messages: list[dict[str, Any]] = []  # without the system message
        url = urlsplit(config.url)
        self._url = url
        self._root = url.path[: -len("/v1")] if url.path.endswith("/v1") else url.path
        self._tunnel = (
            SshTunnel(config.ssh_tunnel, url.hostname, url.port or 80, config.ssh_command)
            if config.ssh_tunnel
            else None
        )
        self._context: int | None | bool = None  # tokens; False once the server cannot tell

    @property
    def title(self) -> str:
        return self.config.title or f"Local LLM ({self.config.name})"

    def reset(self) -> None:
        self.messages.clear()

    def close(self) -> None:
        """Close the ssh tunnel, if one is open (it reopens on the next prompt)."""
        if self._tunnel is not None:
            self._tunnel.close()

    # ---- one prompt --------------------------------------------------------------------
    def send(self, prompt: str, tools: Tools, cancel: threading.Event) -> Iterator[ChatEvent]:
        start = len(self.messages)
        self.messages.append({"role": "user", "content": prompt})
        try:
            yield from self._turns(tools, cancel)
        except LocalLLMError as exc:
            del self.messages[start:]
            yield Failed(f"{self.title}: {exc}")
        except BaseException:
            del self.messages[start:]
            raise

    def _turns(self, tools: Tools, cancel: threading.Event) -> Iterator[ChatEvent]:
        for _ in range(MAX_TOOL_ROUNDS):
            try:
                yield from self._prepare(tools, cancel)
                reply = yield from self._stream_once(tools, cancel)
            except Stopped:
                yield Finished("stopped")
                return
            text, calls, finish = reply
            assistant: dict[str, Any] = {"role": "assistant", "content": text}
            if calls:
                assistant["tool_calls"] = calls
            self.messages.append(assistant)
            if finish == "length":
                for call in calls:  # cut off: never run, but answer every call
                    self._tool_message(call["id"], "ERROR: the reply was cut off (max tokens)")
                yield Finished("max_tokens")
                return
            if not calls:
                yield Finished("done")
                return
            for call in calls:
                if cancel.is_set():
                    self._tool_message(call["id"], "ERROR: stopped by the user")
                    continue
                self._tool_message(call["id"], self._run_call(tools, call))
            if cancel.is_set():
                yield Finished("stopped")
                return
        yield Notice(f"(stopped after {MAX_TOOL_ROUNDS} model calls for one prompt)")
        yield Finished("max_tool_rounds")

    # ---- before each request -----------------------------------------------------------
    def _connection(self, timeout: float) -> http.client.HTTPConnection:
        if self._tunnel is not None:
            if self._tunnel.local_port is None:
                raise LocalLLMError("the ssh tunnel is not open")
            return http.client.HTTPConnection("127.0.0.1", self._tunnel.local_port, timeout=timeout)
        cls = (
            http.client.HTTPSConnection
            if self._url.scheme == "https"
            else http.client.HTTPConnection
        )
        return cls(self._url.hostname, self._url.port, timeout=timeout)

    def _prepare(self, tools: Tools, cancel: threading.Event) -> Iterator[ChatEvent]:
        if self._tunnel is not None and not self._tunnel.is_open:
            yield Notice(f"(opening an ssh tunnel to {self.config.ssh_tunnel})")
            try:
                self._tunnel.open(cancel.is_set)
            except TunnelError as exc:
                if cancel.is_set():
                    raise Stopped from None
                raise LocalLLMError(str(exc)) from None
        yield from self._wait_for_slot(cancel)
        yield from self._trim(tools)

    def _get_json(self, path: str) -> Any:
        """GET a server endpoint; None if it is missing or fails (servers differ)."""
        conn = self._connection(5)
        try:
            conn.request("GET", self._root + path, headers={"Accept": "application/json"})
            resp = conn.getresponse()
            if resp.status != 200:
                return None
            return json.loads(resp.read())
        except (OSError, http.client.HTTPException, ValueError):
            return None
        finally:
            conn.close()

    def _wait_for_slot(self, cancel: threading.Event) -> Iterator[ChatEvent]:
        told = False
        while True:
            slots = self._get_json("/slots")
            busy = (
                isinstance(slots, list)
                and slots
                and all(isinstance(x, dict) and x.get("is_processing") for x in slots)
            )
            if not busy:
                return
            if not told:
                told = True
                yield Notice("(server busy with another request: waiting for it to finish)")
            if cancel.wait(SLOT_POLL):
                raise Stopped

    def context_limit(self) -> int | None:
        """The server's context size in tokens: the config's, else llama.cpp's /props."""
        if self.config.context_tokens:
            return self.config.context_tokens
        if self._context is None:
            props = self._get_json("/props")
            n_ctx = None
            if isinstance(props, dict):
                n_ctx = (props.get("default_generation_settings") or {}).get("n_ctx")
            self._context = int(n_ctx) if isinstance(n_ctx, int) and n_ctx > 0 else False
        return self._context or None

    def _estimate(self, tools: Tools) -> int:
        body = self._request_body(tools)
        return int(len(json.dumps(body["messages"])) / CHARS_PER_TOKEN) + int(
            len(json.dumps(body.get("tools", []))) / CHARS_PER_TOKEN
        )

    def _trim(self, tools: Tools) -> Iterator[ChatEvent]:
        limit = self.context_limit()
        if not limit:
            return
        budget = int(limit * CONTEXT_SHARE)
        dropped = 0
        while self._estimate(tools) > budget:
            prompts = [
                i
                for i, m in enumerate(self.messages)
                if m["role"] == "user" and isinstance(m["content"], str)
            ]
            if len(prompts) < 2:
                break  # only the current exchange is left: the server decides
            del self.messages[: prompts[1]]
            dropped += 1
        if dropped:
            yield Notice(
                f"(trimmed the {dropped} oldest exchange{'s' if dropped > 1 else ''} "
                f"to fit the model's {limit}-token context)"
            )

    def _run_call(self, tools: Tools, call: dict[str, Any]) -> str:
        fn = call["function"]
        try:
            args = json.loads(fn["arguments"] or "{}")
        except json.JSONDecodeError:
            return "ERROR: " + json.dumps({"INVALID_JSON": fn["arguments"]})
        if not isinstance(args, dict):
            return "ERROR: tool arguments must be a JSON object"
        outcome = tools.call(fn["name"], args)
        seen = " (with an image this model cannot see)" if outcome.images else ""
        return ("ERROR: " if outcome.is_error else "") + outcome.content + seen

    def _tool_message(self, call_id: str, content: str) -> None:
        self.messages.append({"role": "tool", "tool_call_id": call_id, "content": content})

    # ---- one request -------------------------------------------------------------------
    def _request_body(self, tools: Tools) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": [{"role": "system", "content": self.system}, *self.messages],
            "stream": True,
        }
        if self.config.max_tokens:
            body["max_tokens"] = self.config.max_tokens
        if self.config.tools and tools.specs:
            body["tools"] = [tool_param(s) for s in tools.specs]
        return body

    def _stream_once(self, tools: Tools, cancel: threading.Event):
        """Stream one reply; returns (text, tool_calls, finish_reason). Raises Stopped."""
        cfg = self.config
        url = self._url
        conn = self._connection(cfg.timeout)
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        try:
            key = cfg.api_key()
        except Exception as exc:  # noqa: BLE001 - the command's failure, shown to the user
            raise LocalLLMError(f"api_key_command failed: {exc}") from None
        if key is None and self._api_key is not None:
            try:
                key = self._api_key()
            except Exception as exc:  # noqa: BLE001 - e.g. a locked keyring, shown to the user
                raise LocalLLMError(f"cannot read the API key: {exc}") from None
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = json.dumps(self._request_body(tools)).encode()
        done = threading.Event()
        try:
            try:
                conn.request("POST", f"{url.path}/chat/completions", body, headers)
                sock = conn.sock
                _watch(cancel, done, sock)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                if cancel.is_set():
                    raise Stopped from None
                if isinstance(exc, TimeoutError):
                    raise LocalLLMError(
                        f"no reply from {cfg.url} within {cfg.timeout:g} s"
                    ) from None
                raise LocalLLMError(f"cannot reach {cfg.url} ({exc})") from None
            if resp.status != 200:
                detail = resp.read(500).decode(errors="replace").strip()
                raise LocalLLMError(f"HTTP {resp.status} from the server: {detail}")
            return (yield from self._read_stream(resp, cancel))
        finally:
            done.set()
            conn.close()

    def _read_stream(self, resp, cancel: threading.Event):
        text: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        finish = None
        thinking_shown = False
        while True:
            try:
                raw = resp.readline()
            except (OSError, ValueError, http.client.HTTPException) as exc:
                if cancel.is_set():
                    raise Stopped from None
                if isinstance(exc, TimeoutError):
                    raise LocalLLMError(f"no token for {self.config.timeout:g} s") from None
                raise LocalLLMError(f"the stream broke ({exc})") from None
            if cancel.is_set():
                raise Stopped
            if not raw:
                break
            line = raw.decode(errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if "error" in chunk:
                err = chunk["error"]
                raise LocalLLMError(err.get("message", str(err)) if isinstance(err, dict) else err)
            for choice in chunk.get("choices", ()):
                delta = choice.get("delta") or {}
                if delta.get("reasoning_content") and not thinking_shown:
                    thinking_shown = True
                    yield Notice("(thinking...)")
                if delta.get("content"):
                    text.append(delta["content"])
                    yield TextDelta(delta["content"])
                for tc in delta.get("tool_calls") or ():
                    slot = calls.setdefault(
                        tc.get("index", len(calls)),
                        {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                    )
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    slot["function"]["name"] += fn.get("name") or ""
                    slot["function"]["arguments"] += fn.get("arguments") or ""
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
        ordered = [calls[i] for i in sorted(calls)]
        for i, call in enumerate(ordered):
            call["id"] = call["id"] or f"call_{len(self.messages)}_{i}"
        return "".join(text), ordered, finish


def _watch(cancel: threading.Event, done: threading.Event, sock) -> None:
    """Shut ``sock`` when ``cancel`` is set before ``done``: unblocks a worker waiting to read."""
    if sock is None:
        return

    def watcher() -> None:
        while not done.is_set():
            if cancel.wait(0.1):
                if not done.is_set():
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                return

    threading.Thread(target=watcher, name="local-llm-stop", daemon=True).start()
