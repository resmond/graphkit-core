"""claude_chat: the Messages API turn loop against a scripted fake client (no network)."""

import threading
from types import SimpleNamespace as NS

import anthropic
import httpx2
import pytest

from graphkit_core.chat.backend import Failed, Finished, Notice, TextDelta
from graphkit_core.claude_chat import ClaudeBackend, echo_content
from graphkit_core.claude_chat.backend import FALLBACK_BETA, NOT_SIGNED_IN
from graphkit_core.tools import DirectTools, ToolSpec

ADD_SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
    "required": ["a", "b"],
    "additionalProperties": False,
}


# ---- a scripted stand-in for anthropic.Anthropic ---------------------------------------
def text(t):
    return NS(type="text", text=t)


def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_)


def fallback(to):
    return NS(type="fallback", to=NS(model=to))


def message(content, stop_reason="end_turn", stop_details=None):
    return NS(content=content, stop_reason=stop_reason, stop_details=stop_details)


def turn(final, events=None, raise_after=None):
    """One streamed model call: its events (default: a text event per text block), then the
    final message, or ``raise_after`` raised from the iterator."""
    if events is None:
        events = [NS(type="text", text=b.text) for b in final.content if b.type == "text"]
    return {"events": events, "final": final, "raise": raise_after}


class FakeStream:
    def __init__(self, script):
        self.script = script

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        yield from self.script["events"]
        if self.script["raise"] is not None:
            raise self.script["raise"]

    def get_final_message(self):
        return self.script["final"]


class FakeClient:
    def __init__(self, *turns):
        self.turns = list(turns)
        self.requests = []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **params):
        self.requests.append({**params, "messages": list(params["messages"])})
        script = self.turns.pop(0)
        if isinstance(script, BaseException):
            raise script
        return FakeStream(script)


def backend(*turns):
    client = FakeClient(*turns)
    return ClaudeBackend(client_factory=lambda: client), client


def run(b, prompt, tools=None, cancel=None):
    return list(b.send(prompt, tools or DirectTools(), cancel or threading.Event()))


# ---- tests -----------------------------------------------------------------------------
def test_a_text_reply_streams_and_is_kept():
    b, client = backend(turn(message([text("Hello"), text(" there")])))
    events = run(b, "hi")
    assert events == [TextDelta("Hello"), TextDelta(" there"), Finished("done")]
    assert [m["role"] for m in b.messages] == ["user", "assistant"]


def test_request_shape():
    tools = DirectTools([ToolSpec("add", "Add.", lambda a, b: a + b, ADD_SCHEMA)])
    b, client = backend(turn(message([text("ok")])))
    run(b, "hi", tools)
    req = client.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["output_config"] == {"effort": "medium"}
    assert req["betas"] == [FALLBACK_BETA] and req["fallbacks"] == "default"
    assert req["cache_control"] == {"type": "ephemeral"}
    assert req["tools"] == [
        {
            "name": "add",
            "description": "Add.",
            "input_schema": ADD_SCHEMA,
            "eager_input_streaming": True,
        }
    ]
    # Claude Opus 5.5: thinking is adaptive when omitted; no sampling parameters
    assert not {"thinking", "temperature", "top_p", "top_k"} & set(req)


def test_tools_run_and_their_results_go_back():
    calls = []
    tools = DirectTools(
        [ToolSpec("add", "Add.", lambda a, b: calls.append((a, b)) or a + b, ADD_SCHEMA)]
    )
    b, client = backend(
        turn(message([text("Adding."), tool_use("t1", "add", {"a": 2, "b": 3})], "tool_use")),
        turn(message([text("It is 5.")])),
    )
    events = run(b, "2+3?", tools)
    assert calls == [(2, 3)]
    assert events[-1] == Finished("done")
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Adding.It is 5."
    second = client.requests[1]["messages"]
    assert second[-1] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "5"}],
    }
    assert [m["role"] for m in b.messages] == ["user", "assistant", "user", "assistant"]


def test_bad_tool_input_is_not_run_and_is_reported():
    calls = []
    tools = DirectTools([ToolSpec("add", "Add.", lambda a, b: calls.append(1), ADD_SCHEMA)])
    b, client = backend(
        turn(message([tool_use("t1", "add", {"a": "two"})], "tool_use")),
        turn(message([text("Sorry.")])),
    )
    run(b, "go", tools)
    assert calls == []
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "INVALID_INPUT" in result["content"]


def test_refusal_is_shown_and_the_prompt_taken_back():
    details = NS(category="cyber", explanation=None)
    b, client = backend(
        turn(message([text("ok")])),
        turn(message([text("Part")], "refusal", details)),
    )
    run(b, "first")
    events = run(b, "second")
    assert isinstance(events[-1], Failed) and "(cyber)" in events[-1].message
    assert [m["content"] for m in b.messages if m["role"] == "user"] == ["first"]


def test_mid_output_fallback_runs_only_the_serving_models_tools():
    calls = []
    tools = DirectTools([ToolSpec("add", "Add.", lambda a, b: calls.append((a, b)), ADD_SCHEMA)])
    thinking = NS(type="thinking", thinking="", signature="s")
    content = [
        thinking,
        text("Let me "),
        tool_use("old", "add", {"a": 1, "b": 1}),
        fallback("claude-opus-5"),
        text("Adding."),
        tool_use("new", "add", {"a": 4, "b": 4}),
    ]
    events = [NS(type="content_block_start", content_block=content[3])]
    b, client = backend(
        turn(message(content, "tool_use"), events=events),
        turn(message([text("Done.")])),
    )
    out = run(b, "go", tools)
    assert calls == [(4, 4)]
    assert Notice("(declined by claude-opus-5-5; continued on claude-opus-5)") in out
    echoed = b.messages[1]["content"]
    assert [x.type for x in echoed] == ["text", "fallback", "text", "tool_use"]
    assert echoed[-1].id == "new"


def test_echo_content_without_fallback_is_unchanged():
    content = [NS(type="thinking"), text("a"), tool_use("t", "x", {})]
    assert echo_content(content) == content


def test_max_tokens_with_a_tool_call_never_runs_it():
    calls = []
    tools = DirectTools([ToolSpec("add", "Add.", lambda a, b: calls.append(1), ADD_SCHEMA)])
    b, client = backend(turn(message([tool_use("t1", "add", {"a": 1})], "max_tokens")))
    events = run(b, "go", tools)
    assert calls == [] and events[-1] == Finished("max_tokens")
    assert b.messages[-1]["content"][0]["is_error"] is True  # every tool_use is answered


def test_stop_while_streaming_keeps_only_the_prompt():
    cancel = threading.Event()

    class Stopping(list):
        def __iter__(self):
            yield NS(type="text", text="Hel")
            cancel.set()
            yield NS(type="text", text="lo")

    b, client = backend(turn(message([text("Hello")]), events=Stopping()))
    events = run(b, "hi", cancel=cancel)
    assert events == [TextDelta("Hel"), Finished("stopped")]
    assert b.messages == [{"role": "user", "content": "hi"}]


def test_unparseable_tool_json_is_asked_again():
    b, client = backend(
        turn(message([]), events=[], raise_after=ValueError("bad json")),
        turn(message([text("ok")])),
    )
    events = run(b, "go")
    assert Notice("(tool input was not valid JSON; asking again)") in events
    assert events[-1] == Finished("done")


def test_repeated_bad_json_fails_and_rolls_back():
    bad = [turn(message([]), events=[], raise_after=ValueError("bad")) for _ in range(3)]
    b, client = backend(*bad)
    events = run(b, "go")
    assert isinstance(events[-1], Failed) and "not valid JSON" in events[-1].message
    assert b.messages == []


def _status_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("nope", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (lambda: _status_error(anthropic.AuthenticationError, 401), NOT_SIGNED_IN),
        (
            lambda: TypeError("Could not resolve authentication method. Expected one of ..."),
            NOT_SIGNED_IN,
        ),
        (lambda: _status_error(anthropic.RateLimitError, 429), "Claude: rate limited"),
        (lambda: _status_error(anthropic.InternalServerError, 500), "Claude: API error 500: nope"),
    ],
)
def test_api_errors_fail_cleanly_and_roll_back(error, expected):
    b, client = backend(error())
    events = run(b, "hi")
    assert events == [Failed(expected)]
    assert b.messages == []


def test_reset_forgets_the_conversation():
    b, client = backend(turn(message([text("ok")])))
    run(b, "hi")
    b.reset()
    assert b.messages == []
