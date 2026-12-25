"""The editor link's protocol (no Qt): JSON-RPC 2.0, one JSON message per line (D18).

A client (the VS Code extension, a script, later the MCP shim) connects to the app's local
socket and first calls ``rpc.hello`` with the token from the discovery file. Then:

- ``tools.list`` {initiator}: the tools that initiator is offered (the chats' ``ToolSpec``s);
- ``tools.call`` {name, args, initiator}: run one; the result is ``{content, is_error}``,
  as a chat sees it;
- host methods (``view.show``...), added by the app.

``initiator`` says who asked:
- ``user``: the person acted in the editor. Every tool, no approval dialog.
- ``agent``: a model asked. The agent's tool profile, and the app's approval dialog for tools
  that need it.
- ``host-agent``: a model asked through a host that has already asked the person before each
  tool call (Claude Code's permission prompt, through the MCP bridge ``rpc.mcp``). The agent's
  tool profile, approved once, in the host. This adds no trust: a process with the token can
  already call as ``user``.

The app sends notifications (no ``id``): ``workItems.changed``, ``selection.changed``...

The ``Dispatcher`` turns one line into one reply line; the transport (``rpc.server``, Qt)
reads lines, writes replies and keeps a ``Session`` per connection.

A tool may answer later (``tools.Later``: it waits for the person, or for a movement to end). A
transport that passes ``later`` to ``handle`` gets that reply when it comes; meanwhile other
requests are answered, so replies may come out of order (match them by ``id``).

A question to the person may be answered later in the same way (``approvals``). A client that stops
waiting sends the notification ``tools.withdraw`` {id}, with the id of its request: the question
goes, and its action never runs. ``Dispatcher.left`` does that for a client that leaves.
"""

from __future__ import annotations

import hmac
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from graphkit_core.tools import (
    REFUSED,
    Later,
    ToolOutcome,
    ToolSpec,
    check_args,
    start_handler,
    when_approved,
)

PROTOCOL = 1
INITIATORS = ("user", "agent", "host-agent")
MAX_LINE = 16_000_000  # bytes; a material's text is the largest thing sent

# JSON-RPC error codes (the standard ones, then this protocol's)
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
NOT_AUTHENTICATED = -32001
PROTOCOL_MISMATCH = -32002

Offered = Callable[[ToolSpec, str], bool]  # (spec, initiator) -> offered?
# asks the person: yes, no, or a ``Later`` that is resolved with their answer
Approver = Callable[[ToolSpec, Mapping[str, Any]], "bool | Later"]
CANNOT_WAIT = "this needs the person's approval, and this connection cannot wait for it"
GONE = "Claude no longer waits for it"
Called = Callable[[str, Mapping[str, Any], ToolOutcome, str], None]  # name, args, out, initiator
Method = Callable[[Mapping[str, Any]], Any]


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


@dataclass
class Session:
    """One connection: authenticated after ``rpc.hello``."""

    authenticated: bool = False
    client: str = ""
    agent: str = ""  # the program behind a bridge, by its own name


def notification(method: str, params: Mapping[str, Any] | None = None) -> str:
    """A notification line (no id), as the app sends them."""
    msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = dict(params)
    return json.dumps(msg, default=str, ensure_ascii=False)


def describe(spec: ToolSpec) -> dict[str, Any]:
    return {
        "name": spec.name,
        "description": spec.description,
        "schema": dict(spec.current_schema()),
        "needs_approval": spec.needs_approval,
        "group": spec.group,
        "effect": spec.side_effect,
    }


class Dispatcher:
    """Answers requests for one app: its tools, its host methods and its hello."""

    def __init__(
        self,
        token: str,
        specs: Callable[[], Sequence[ToolSpec]],
        offered: Offered,
        approver: Approver | None = None,
        info: Callable[[], Mapping[str, Any]] | None = None,
        called: Called | None = None,
        calling: Callable[[str, str], None] | None = None,
        refuse: Callable[[ToolSpec, str], str] | None = None,
    ) -> None:
        self.token = token
        self.specs = specs
        self.offered = offered
        self.approver = approver
        self.info = info or (lambda: {})
        self.called = called
        self.calling = calling  # (name, initiator), just before a tool runs
        self.refuse = refuse  # (spec, initiator) -> why this call may not run now ("": it may)
        self.methods: dict[str, Method] = {}
        self._asked: dict[tuple[int, Any], Later] = {}  # (session, request id) -> its question

    def add_method(self, name: str, method: Method) -> None:
        """A host method (``view.show``...): called with the params, returns the result."""
        if name.startswith(("rpc.", "tools.")):
            raise ValueError(f"{name}: rpc.* and tools.* are the protocol's own")
        self.methods[name] = method

    # ---- one line in, one line out ---------------------------------------------------------
    def handle(
        self,
        session: Session,
        line: str | bytes,
        later: Callable[[str], None] | None = None,
    ) -> str | None:
        """The reply line for a request line; None for a notification from the client, and for
        a reply that comes later (through ``later``, when the transport gives it)."""
        try:
            msg = json.loads(line)
        except (ValueError, UnicodeDecodeError) as exc:
            return _error(None, RpcError(PARSE_ERROR, f"not JSON: {exc}"))
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return _error(_id(msg), RpcError(INVALID_REQUEST, "not a JSON-RPC 2.0 request"))
        rid, method, params = msg.get("id"), msg["method"], msg.get("params", {})
        if not isinstance(params, dict):
            return _error(rid, RpcError(INVALID_PARAMS, "params must be an object"))
        try:
            if method == "tools.withdraw" and session.authenticated:
                self.withdraw(session, params.get("id"))
                return None if "id" not in msg else _reply(rid, {"ok": True})
            result = self._dispatch(session, str(method), params, later is not None, rid)
        except RpcError as exc:
            return None if "id" not in msg else _error(rid, exc)
        except Exception as exc:  # noqa: BLE001 - reported to the client, the app goes on
            return (
                None
                if "id" not in msg
                else _error(rid, RpcError(INTERNAL_ERROR, f"{type(exc).__name__}: {exc}"))
            )
        if "id" not in msg:
            return None
        if isinstance(result, Later):
            assert later is not None
            result.then(lambda outcome, _error: later(_reply(rid, _described(outcome))))
            return None
        return _reply(rid, result)

    def _dispatch(
        self,
        session: Session,
        method: str,
        params: Mapping[str, Any],
        can_wait: bool = False,
        rid: Any = None,
    ) -> Any:
        if method == "rpc.hello":
            return self._hello(session, params)
        if not session.authenticated:
            raise RpcError(NOT_AUTHENTICATED, "call rpc.hello with the token first")
        if method == "tools.list":
            initiator = _initiator(params)
            return [describe(s) for s in self.specs() if self.offered(s, initiator)]
        if method == "tools.call":
            return self._call(params, can_wait, (id(session), rid))
        if method in self.methods:
            return self.methods[method](params)
        raise RpcError(METHOD_NOT_FOUND, f"no method {method!r}")

    def _hello(self, session: Session, params: Mapping[str, Any]) -> Any:
        token = params.get("token")
        if not isinstance(token, str) or not hmac.compare_digest(token, self.token):
            raise RpcError(NOT_AUTHENTICATED, "wrong token")
        protocol = params.get("protocol", PROTOCOL)
        if protocol != PROTOCOL:
            raise RpcError(
                PROTOCOL_MISMATCH, f"the app speaks protocol {PROTOCOL}", {"protocol": PROTOCOL}
            )
        session.authenticated = True
        session.client = str(params.get("client", ""))
        session.agent = str(params.get("agent", ""))
        return {"protocol": PROTOCOL, **self.info(), "methods": sorted(self.methods)}

    # ---- questions to the person -----------------------------------------------------------
    def withdraw(self, session: Session, rid: Any, why: str = GONE) -> None:
        """The client no longer waits for the answer to its request ``rid``."""
        if isinstance(rid, str | int):
            answer = self._asked.pop((id(session), rid), None)
            if answer is not None:
                answer.resolve(why, error=True)

    def left(self, session: Session) -> None:
        """A client is gone, and its questions with it."""
        for key in [k for k in self._asked if k[0] == id(session)]:
            self.withdraw(session, key[1])

    def _ask(
        self, spec: ToolSpec, args: Mapping[str, Any], can_wait: bool, key: tuple[int, Any]
    ) -> bool | Later:
        answer = self.approver(spec, args) if self.approver else False
        if isinstance(answer, Later) and not answer.done:
            if not can_wait:
                answer.resolve(CANNOT_WAIT, error=True)
            else:
                self._asked[key] = answer
                answer.then(lambda _yes, _gone: self._asked.pop(key, None))
        return answer

    def _call(
        self, params: Mapping[str, Any], can_wait: bool = False, key: tuple[int, Any] = (0, None)
    ) -> dict[str, Any] | Later:
        name, args = params.get("name"), params.get("args", {})
        if not isinstance(name, str) or not isinstance(args, dict):
            raise RpcError(INVALID_PARAMS, "tools.call takes {name: str, args: object}")
        initiator = _initiator(params)
        spec = next((s for s in self.specs() if s.name == name), None)

        def said(outcome: ToolOutcome) -> ToolOutcome:
            if self.called:
                self.called(name, args, outcome, initiator)
            return outcome

        def refused(why: str) -> ToolOutcome:
            return said(ToolOutcome(why, is_error=True))

        def run() -> ToolOutcome | Later:
            assert spec is not None
            if self.refuse is not None and (why := self.refuse(spec, initiator)):
                return refused(why)
            if self.calling:
                self.calling(name, initiator)
            out = start_handler(spec, args)
            # ``called`` hears how it stands now: the call itself is over, only its reply waits
            said(ToolOutcome(out.now) if isinstance(out, Later) else out)
            return out

        if spec is None or not self.offered(spec, initiator):
            result = refused(f"{name} is not offered to this {initiator}")
        elif initiator != "agent" or not spec.needs_approval:
            result = run()
        elif self.refuse is not None and (why := self.refuse(spec, initiator)):
            result = refused(why)
        elif check_args(spec.current_schema(), args):
            result = run()  # the handler never starts: the caller is told what is wrong
        else:
            answer = self._ask(spec, args, can_wait, key)
            if isinstance(answer, Later):
                answer.then(
                    lambda yes, gone: (
                        None if yes is True and not gone else refused(str(yes) if gone else REFUSED)
                    )
                )
                result = when_approved(answer, run)
            else:
                result = run() if answer else refused(REFUSED)
        if isinstance(result, Later):
            return result if can_wait else _described(ToolOutcome(result.now))
        return _described(result)


def _described(outcome: ToolOutcome) -> dict[str, Any]:
    out: dict[str, Any] = {"content": outcome.content, "is_error": outcome.is_error}
    if outcome.images:
        out["images"] = [{"media_type": m, "data": d} for m, d in outcome.images]
    return out


def _reply(rid: Any, result: Any) -> str:
    return json.dumps(
        {"jsonrpc": "2.0", "id": rid, "result": result}, default=str, ensure_ascii=False
    )


def _initiator(params: Mapping[str, Any]) -> str:
    initiator = params.get("initiator", "agent")  # unsaid: the cautious choice
    if initiator not in INITIATORS:
        raise RpcError(INVALID_PARAMS, f"initiator is one of {', '.join(INITIATORS)}")
    return str(initiator)


def _id(msg: Any) -> Any:
    return msg.get("id") if isinstance(msg, dict) else None


def _error(rid: Any, exc: RpcError) -> str:
    err: dict[str, Any] = {"code": exc.code, "message": exc.message}
    if exc.data is not None:
        err["data"] = exc.data
    return json.dumps({"jsonrpc": "2.0", "id": rid, "error": err}, default=str)
