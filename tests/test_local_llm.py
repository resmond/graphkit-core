"""local_llm: config, and the backend against a scripted OpenAI-compatible server on loopback."""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from graphkit_core.chat.backend import Failed, Finished, Notice, TextDelta
from graphkit_core.local_llm import LLMConfigError, LocalLLMBackend, LocalLLMConfig
from graphkit_core.local_llm import backend as llm_backend
from graphkit_core.source_config import ConfigError, load_llms
from graphkit_core.tools import DirectTools, ToolSpec

ADD_SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
    "required": ["a", "b"],
    "additionalProperties": False,
}


def sse(*chunks):
    return ("sse", list(chunks))


def delta(content=None, reasoning=None, tool_calls=None, finish=None):
    d = {}
    if content is not None:
        d["content"] = content
    if reasoning is not None:
        d["reasoning_content"] = reasoning
    if tool_calls is not None:
        d["tool_calls"] = tool_calls
    return {"choices": [{"index": 0, "delta": d, "finish_reason": finish}]}


class Server:
    """Scripted POST replies; GET endpoints from ``gets`` (path -> list of JSON bodies, the last
    one repeated; a missing path is a 404, as on servers without llama.cpp's extras)."""

    def __init__(self, *replies, gets=None):
        self.replies = list(replies)
        self.gets = {k: list(v) for k, v in (gets or {}).items()}
        self.requests = []
        self.stop = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802 - http.server API
                bodies = outer.gets.get(self.path)
                if not bodies:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = json.dumps(bodies.pop(0) if len(bodies) > 1 else bodies[0]).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):  # noqa: N802 - http.server API
                length = int(self.headers["Content-Length"])
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": json.loads(self.rfile.read(length)),
                    }
                )
                kind, *rest = outer.replies.pop(0)
                if kind == "status":
                    code, text = rest
                    self.send_response(code)
                    self.send_header("Content-Length", str(len(text)))
                    self.end_headers()
                    self.wfile.write(text.encode())
                    return
                if kind == "hang":  # a server still reading a long prompt
                    outer.stop.wait(10)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in rest[0]:
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        ).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"

    def close(self):
        self.stop.set()
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def serve():
    servers = []

    def start(*replies, gets=None, **cfg):
        s = Server(*replies, gets=gets)
        servers.append(s)
        config = LocalLLMConfig.from_mapping("test", {"url": s.url, **cfg})
        return LocalLLMBackend(config, system="SYS"), s

    yield start
    for s in servers:
        s.close()


def run(b, prompt, tools=None, cancel=None):
    return list(b.send(prompt, tools or DirectTools(), cancel or threading.Event()))


def test_config_defaults_and_checks():
    c = LocalLLMConfig.from_mapping("x", {"url": "http://127.0.0.1:8080/v1/"})
    assert (c.url, c.model, c.tools, c.timeout, c.max_tokens) == (
        "http://127.0.0.1:8080/v1",
        "local",
        True,
        900.0,
        None,
    )
    with pytest.raises(LLMConfigError, match="api_key_command"):
        LocalLLMConfig.from_mapping("x", {"url": "http://h/v1", "api_key": "secret"})
    with pytest.raises(LLMConfigError, match="unknown keys"):
        LocalLLMConfig.from_mapping("x", {"url": "http://h/v1", "temprature": 1})
    with pytest.raises(LLMConfigError, match="url"):
        LocalLLMConfig.from_mapping("x", {"url": "127.0.0.1:8080"})


def test_load_llms_from_the_local_config(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text('[llm.local]\nurl = "http://127.0.0.1:8080/v1"\ntools = false\n')
    llms = load_llms(path)
    assert list(llms) == ["local"] and llms["local"].tools is False
    path.write_text('[llm.bad]\nurl = "http://h/v1"\napi_key = "x"\n')
    with pytest.raises(ConfigError):
        load_llms(path)


def test_a_text_reply_streams(serve):
    b, server = serve(sse(delta("Hel"), delta("lo"), delta(finish="stop")))
    events = run(b, "hi")
    assert events == [TextDelta("Hel"), TextDelta("lo"), Finished("done")]
    req = server.requests[0]
    assert req["path"] == "/v1/chat/completions"
    assert req["body"]["stream"] is True and req["body"]["model"] == "local"
    assert req["body"]["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "hi"},
    ]
    assert "tools" not in req["body"]  # no tools offered
    assert b.messages[-1] == {"role": "assistant", "content": "Hello"}


def test_thinking_is_a_notice_not_text(serve):
    b, _ = serve(
        sse(delta(reasoning="hmm"), delta(reasoning="..."), delta("Yes"), delta(finish="stop"))
    )
    events = run(b, "q")
    assert events == [Notice("(thinking...)"), TextDelta("Yes"), Finished("done")]
    assert b.messages[-1]["content"] == "Yes"  # reasoning is not sent back


def test_a_streamed_tool_call_runs_and_its_result_goes_back(serve):
    calls = []
    tools = DirectTools(
        [ToolSpec("add", "Add.", lambda a, b: calls.append((a, b)) or a + b, ADD_SCHEMA)]
    )
    first = sse(
        delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "add", "arguments": ""}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": '{"a": 2,'}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": ' "b": 3}'}}]),
        delta(finish="tool_calls"),
    )
    b, server = serve(first, sse(delta("5"), delta(finish="stop")))
    events = run(b, "2+3?", tools)
    assert calls == [(2, 3)]
    assert events[-1] == Finished("done")
    offered = server.requests[0]["body"]["tools"][0]
    assert offered == {
        "type": "function",
        "function": {"name": "add", "description": "Add.", "parameters": ADD_SCHEMA},
    }
    sent = server.requests[1]["body"]["messages"]
    assert sent[-2]["tool_calls"][0]["function"] == {"name": "add", "arguments": '{"a": 2, "b": 3}'}
    assert sent[-1] == {"role": "tool", "tool_call_id": "c1", "content": "5"}


def test_bad_tool_arguments_are_reported_not_run(serve):
    calls = []
    tools = DirectTools([ToolSpec("add", "Add.", lambda a, b: calls.append(1), ADD_SCHEMA)])
    bad = sse(
        delta(
            tool_calls=[{"index": 0, "id": "c1", "function": {"name": "add", "arguments": "{a:"}}]
        ),
        delta(finish="tool_calls"),
    )
    b, server = serve(bad, sse(delta("sorry"), delta(finish="stop")))
    run(b, "go", tools)
    assert calls == []
    assert server.requests[1]["body"]["messages"][-1]["content"].startswith(
        'ERROR: {"INVALID_JSON"'
    )


def test_cut_off_tool_call_is_answered_not_run(serve):
    calls = []
    tools = DirectTools([ToolSpec("add", "Add.", lambda a, b: calls.append(1), ADD_SCHEMA)])
    cut = sse(
        delta(
            tool_calls=[{"index": 0, "id": "c1", "function": {"name": "add", "arguments": '{"a"'}}]
        ),
        delta(finish="length"),
    )
    b, _ = serve(cut)
    events = run(b, "go", tools)
    assert calls == [] and events[-1] == Finished("max_tokens")
    assert b.messages[-1]["role"] == "tool" and b.messages[-1]["content"].startswith("ERROR")


def test_http_error_fails_and_takes_the_prompt_back(serve):
    b, _ = serve(("status", 500, "model not loaded"))
    events = run(b, "hi")
    assert events == [Failed("Local LLM (test): HTTP 500 from the server: model not loaded")]
    assert b.messages == []


def test_an_error_chunk_fails(serve):
    b, _ = serve(sse(delta("par"), {"error": {"message": "context full"}}))
    events = run(b, "hi")
    assert events[-1] == Failed("Local LLM (test): context full")
    assert b.messages == []


def test_unreachable_server_fails_cleanly():
    config = LocalLLMConfig.from_mapping("off", {"url": "http://127.0.0.1:9/v1", "timeout": 5})
    b = LocalLLMBackend(config)
    events = run(b, "hi")
    assert len(events) == 1 and "cannot reach http://127.0.0.1:9/v1" in events[0].message
    assert b.messages == []


def test_stop_while_the_server_reads_the_prompt(serve):
    b, _ = serve(("hang",))
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    t0 = time.monotonic()
    events = run(b, "long prompt", cancel=cancel)
    assert events == [Finished("stopped")]
    assert time.monotonic() - t0 < 3  # the socket is shut, not left to time out
    assert b.messages == [{"role": "user", "content": "long prompt"}]


def test_api_key_command_sends_a_bearer_token(serve):
    b, server = serve(
        sse(delta("ok"), delta(finish="stop")), api_key_command="echo s3cret", max_tokens=64
    )
    run(b, "hi")
    req = server.requests[0]
    assert req["headers"]["Authorization"] == "Bearer s3cret"
    assert req["body"]["max_tokens"] == 64


def test_a_key_from_the_host_is_sent_unless_the_config_has_a_command(serve):
    ok = sse(delta("ok"), delta(finish="stop"))
    b, server = serve(ok, ok)
    run(LocalLLMBackend(b.config, api_key=lambda: "from-keyring"), "hi")
    assert server.requests[0]["headers"]["Authorization"] == "Bearer from-keyring"
    cfg = LocalLLMConfig.from_mapping("t", {"url": b.config.url, "api_key_command": "echo cmd"})
    run(LocalLLMBackend(cfg, api_key=lambda: "from-keyring"), "hi")
    assert server.requests[1]["headers"]["Authorization"] == "Bearer cmd"


FAKE_SSH = f"{sys.executable} {Path(__file__).with_name('fake_ssh.py')}"


def test_ssh_tunnel_opens_on_first_use_and_closes(serve):
    b, server = serve(
        sse(delta("one"), delta(finish="stop")),
        sse(delta("two"), delta(finish="stop")),
        ssh_tunnel="gpu-box",
        ssh_command=FAKE_SSH,
    )
    events = run(b, "hi")
    assert events[0] == Notice("(opening an ssh tunnel to gpu-box)")
    assert events[-1] == Finished("done") and TextDelta("one") in events
    assert b._tunnel.is_open
    assert run(b, "again")[0] == TextDelta("two")  # the open tunnel is reused
    proc = b._tunnel._proc
    b.close()
    assert not b._tunnel.is_open and proc.poll() is not None


def test_a_failed_tunnel_fails_the_prompt(serve):
    b, _ = serve(ssh_tunnel="fail", ssh_command=FAKE_SSH)
    events = run(b, "hi")
    assert isinstance(events[-1], Failed) and "Connection refused" in events[-1].message
    assert b.messages == []


def test_ssh_tunnel_needs_plain_http():
    with pytest.raises(LLMConfigError, match="http://"):
        LocalLLMConfig.from_mapping("x", {"url": "https://h/v1", "ssh_tunnel": "box"})


def test_waits_while_the_server_is_busy(serve, monkeypatch):
    monkeypatch.setattr(llm_backend, "SLOT_POLL", 0.05)
    busy, free = [{"id": 0, "is_processing": True}], [{"id": 0, "is_processing": False}]
    b, server = serve(sse(delta("ok"), delta(finish="stop")), gets={"/slots": [busy, busy, free]})
    events = run(b, "hi")
    assert events[0] == Notice("(server busy with another request: waiting for it to finish)")
    assert events.count(events[0]) == 1 and events[-1] == Finished("done")


def test_stop_while_waiting_for_a_busy_server(serve, monkeypatch):
    monkeypatch.setattr(llm_backend, "SLOT_POLL", 0.05)
    b, server = serve(gets={"/slots": [[{"id": 0, "is_processing": True}]]})
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    events = run(b, "hi", cancel=cancel)
    assert events[-1] == Finished("stopped")
    assert server.requests == []  # nothing was sent


def test_old_exchanges_are_trimmed_to_fit_the_context(serve):
    long = "x" * 3000  # ~1000 estimated tokens per prompt; JSON overhead is small beside it
    replies = [sse(delta(f"r{i}"), delta(finish="stop")) for i in range(4)]
    props = {"default_generation_settings": {"n_ctx": 4500}}  # budget: 3/4, ~3375 tokens
    b, server = serve(*replies, gets={"/props": [props]})
    for i in range(3):  # three prompts fit (~3100 estimated tokens)
        assert not any(isinstance(e, Notice) for e in run(b, f"{i} {long}"))
    events = run(b, f"3 {long}")  # a fourth does not: the oldest exchange goes
    assert Notice("(trimmed the 1 oldest exchange to fit the model's 4500-token context)") in events
    sent = [
        m["content"][:1] for m in server.requests[-1]["body"]["messages"] if m["role"] == "user"
    ]
    assert sent == ["1", "2", "3"]


def test_context_tokens_from_the_config_without_props(serve):
    b, _ = serve(context_tokens=1234)
    assert b.context_limit() == 1234
    b2, _ = serve()  # no /props: no limit known, nothing trimmed
    assert b2.context_limit() is None
