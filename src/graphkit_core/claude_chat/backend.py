"""``ClaudeBackend``: a ``ChatBackend`` over the Anthropic Messages API, streamed, with tools.

The turn loop is written out here, not the SDK's beta tool runner: tool calls must go through
the app's ``Tools`` (the GUI-thread bridge, with approval), the conversation lasts across
prompts, and Stop is checked between stream events.

Per request: ``claude-opus-5-5`` by default (thinking is adaptive on it, so ``thinking`` is not
sent), ``effort`` set explicitly (the model's default is medium), the system prompt and the
conversation cached (``cache_control``), and each tool's input streamed as it is generated
(``eager_input_streaming``). The server then no longer checks tool input against the schema,
so the app does (``chat.tools.check_args``) before a handler runs.

Refusals: requests opt into server-side fallback (``fallbacks: "default"``; not on models that
reject it, ``NO_FALLBACK``: Haiku), so a request the model declines is retried on Anthropic's
recommended fallback model in the same stream. After a fallback, the reply is sent back without
the declined attempt's thinking and tool-use blocks (``echo_content``), and only the tools the
serving model asked for are run. A refusal that remains is shown, and the prompt is taken out of
the conversation so it can be rephrased.

Credentials: ``api_key``, a callable the host passes (the app reads the user's keyring), read
when the first request is sent; without one, or when it returns nothing, the SDK's own lookup
(``ANTHROPIC_API_KEY``, or a profile stored by ``ant auth login``).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import anthropic

from graphkit_core.chat.backend import ChatEvent, Failed, Finished, Notice, TextDelta
from graphkit_core.tools import Tools, ToolSpec

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
NO_FALLBACK = ("claude-haiku-",)  # model prefixes that reject ``fallbacks`` (400)
MAX_TOOL_ROUNDS = 25  # model calls per prompt before the backend stops asking
JSON_RETRIES = 2  # re-asks when a streamed tool input is not JSON at all

SYSTEM = "You are an assistant inside a desktop app. Use the tools offered when they help."

NOT_SIGNED_IN = (
    "Claude: no credentials. Set ANTHROPIC_API_KEY, or run `ant auth login`, then send again."
)


def tool_param(spec: ToolSpec) -> dict[str, Any]:
    return {
        "name": spec.name,
        "description": spec.description,
        "input_schema": dict(spec.current_schema()),
        "eager_input_streaming": True,  # streamed request: inputs arrive as generated
    }


def _type(block: Any) -> str | None:
    return getattr(block, "type", None) or (block.get("type") if isinstance(block, dict) else None)


def _boundary(content: Sequence[Any]) -> int:
    """Index of the last ``fallback`` block, or -1."""
    for i in range(len(content) - 1, -1, -1):
        if _type(content[i]) == "fallback":
            return i
    return -1


def echo_content(content: Sequence[Any]) -> list[Any]:
    """A reply's content as it must be sent back: after a mid-output fallback, the blocks before
    the last ``fallback`` block keep only text (and fallback blocks, where they appeared)."""
    cut = _boundary(content)
    if cut < 0:
        return list(content)
    before = [b for b in content[:cut] if _type(b) in ("text", "fallback")]
    return before + list(content[cut:])


class ClaudeBackend:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str = "medium",
        max_tokens: int = 64000,
        system: str = SYSTEM,
        client_factory: Callable[[], Any] | None = None,
        api_key: Callable[[], str | None] | None = None,
        no_key_hint: str = NOT_SIGNED_IN,
    ) -> None:
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.system = system
        self._client_factory = client_factory or self._make_client
        self._api_key = api_key
        self.no_key_hint = no_key_hint  # shown when there is no key or the API refuses it
        self._client: Any = None
        self.messages: list[dict[str, Any]] = []  # the conversation, as the API takes it

    @property
    def title(self) -> str:
        return f"Claude ({self.model})"

    def reset(self) -> None:
        self.messages.clear()

    # ---- one prompt --------------------------------------------------------------------
    def send(self, prompt: str, tools: Tools, cancel: threading.Event) -> Iterator[ChatEvent]:
        start = len(self.messages)
        self.messages.append({"role": "user", "content": prompt})
        try:
            yield from self._turns(tools, cancel, start)
        except anthropic.AuthenticationError:
            del self.messages[start:]
            yield Failed(self.no_key_hint)
        except anthropic.PermissionDeniedError as exc:
            del self.messages[start:]
            yield Failed(f"Claude: not allowed ({exc.message})")
        except anthropic.NotFoundError as exc:
            del self.messages[start:]
            yield Failed(f"Claude: model {self.model!r} not found ({exc.message})")
        except anthropic.RateLimitError as exc:
            del self.messages[start:]
            wait = exc.response.headers.get("retry-after")
            yield Failed("Claude: rate limited" + (f"; retry in {wait} s" if wait else ""))
        except anthropic.APIStatusError as exc:
            del self.messages[start:]
            yield Failed(f"Claude: API error {exc.status_code}: {exc.message}")
        except anthropic.APIConnectionError:
            del self.messages[start:]
            yield Failed("Claude: cannot reach the API (network)")
        except anthropic.AnthropicError as exc:
            del self.messages[start:]
            yield Failed(f"Claude: {exc}")
        except TypeError as exc:
            # SDK 2.x raises TypeError("Could not resolve authentication method ...") when it
            # finds no credentials at all
            del self.messages[start:]
            if "authentication method" not in str(exc):
                raise
            yield Failed(self.no_key_hint)
        except BaseException:
            del self.messages[start:]  # keep the conversation valid for the next prompt
            raise

    def _turns(self, tools: Tools, cancel: threading.Event, start: int) -> Iterator[ChatEvent]:
        for _ in range(MAX_TOOL_ROUNDS):
            message = yield from self._stream_with_retries(tools, cancel)
            if message is None:  # stopped while streaming: nothing of this round is kept
                yield Finished("stopped")
                return
            if message.stop_reason == "refusal":
                del self.messages[start:]
                yield Failed(_refusal_text(message))
                return
            self.messages.append({"role": "assistant", "content": echo_content(message.content)})
            if message.stop_reason == "pause_turn":
                continue
            content = list(message.content)
            tool_uses = [b for b in content[_boundary(content) + 1 :] if _type(b) == "tool_use"]
            if message.stop_reason == "max_tokens":
                if tool_uses:  # truncated input: never run it, but answer every call
                    self._answer_unrun(tool_uses, "the reply hit max_tokens before this call")
                yield Finished("max_tokens")
                return
            if not tool_uses:
                yield Finished("done")
                return
            results = []
            for block in tool_uses:
                if cancel.is_set():
                    results.append(_result(block.id, "stopped by the user", True))
                    continue
                args = block.input
                if not isinstance(args, dict):
                    results.append(_result(block.id, "tool input must be a JSON object", True))
                    continue
                outcome = tools.call(block.name, args)
                results.append(_result(block.id, outcome.content, outcome.is_error, outcome.images))
            self.messages.append({"role": "user", "content": results})
            if cancel.is_set():
                yield Finished("stopped")
                return
        yield Notice(f"(stopped after {MAX_TOOL_ROUNDS} model calls for one prompt)")
        yield Finished("max_tool_rounds")

    def _stream_with_retries(self, tools: Tools, cancel: threading.Event):
        for attempt in range(JSON_RETRIES + 1):
            try:
                return (yield from self._stream_once(tools, cancel))
            except ValueError:
                # a streamed tool input that is not JSON at all; the SDK raises before the
                # tool_use block completes, so there is no call to answer: ask again
                if attempt == JSON_RETRIES:
                    raise anthropic.AnthropicError(
                        "the model's tool input was not valid JSON"
                    ) from None
                yield Notice("(tool input was not valid JSON; asking again)")
        return None

    def _stream_once(self, tools: Tools, cancel: threading.Event):
        client = self._get_client()
        with client.beta.messages.stream(**self._request(tools.specs)) as stream:
            for event in stream:
                if cancel.is_set():
                    return None
                if event.type == "text":
                    yield TextDelta(event.text)
                elif (
                    event.type == "content_block_start" and _type(event.content_block) == "fallback"
                ):
                    to = getattr(getattr(event.content_block, "to", None), "model", None)
                    yield Notice(f"(declined by {self.model}; continued on {to or 'a fallback'})")
            return stream.get_final_message()

    def _request(self, specs: Sequence[ToolSpec]) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": self.system,
            "messages": list(self.messages),
            "output_config": {"effort": self.effort},
            "cache_control": {"type": "ephemeral"},
        }
        if self.uses_fallback:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        if specs:
            params["tools"] = [tool_param(s) for s in specs]
        return params

    @property
    def uses_fallback(self) -> bool:
        return not self.model.startswith(NO_FALLBACK)

    def _make_client(self) -> Any:
        try:
            key = self._api_key() if self._api_key is not None else None
        except Exception as exc:  # noqa: BLE001 - e.g. a locked keyring; shown in the chat
            raise anthropic.AnthropicError(f"cannot read the API key: {exc}") from None
        return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = self._client_factory()
        return self._client

    def _answer_unrun(self, tool_uses: Sequence[Any], why: str) -> None:
        self.messages.append(
            {"role": "user", "content": [_result(b.id, why, True) for b in tool_uses]}
        )


def _result(
    tool_use_id: str, content: str, is_error: bool, images: Sequence[tuple[str, str]] = ()
) -> dict[str, Any]:
    body: Any = content
    if images:  # text, then the pictures (e.g. the graph view)
        body = [{"type": "text", "text": content}] + [
            {"type": "image", "source": {"type": "base64", "media_type": m, "data": d}}
            for m, d in images
        ]
    result = {"type": "tool_result", "tool_use_id": tool_use_id, "content": body}
    if is_error:
        result["is_error"] = True
    return result


def _refusal_text(message: Any) -> str:
    details = getattr(message, "stop_details", None)
    category = getattr(details, "category", None)
    explanation = getattr(details, "explanation", None)
    text = "Claude declined this request"
    if category:
        text += f" ({category})"
    if explanation:
        text += f": {explanation}"
    return text + ". It was taken out of the conversation; rephrase and send again."
