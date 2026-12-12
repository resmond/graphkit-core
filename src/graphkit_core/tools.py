"""Tools a model may call: their description, their result, and a plain (Qt-free) runner.

A ``ToolSpec`` carries what a backend sends to its model (name, description, JSON Schema for
the arguments) and the Python handler that does the work. Backends call tools through the
``Tools`` protocol; ``DirectTools`` runs handlers in the calling thread (scripts, tests), and
a host may run them its own way (qt-graphkit-app's ``chat.bridge.ToolBox`` runs them on the Qt
GUI thread).
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Protocol

NO_ARGS: Mapping[str, Any] = MappingProxyType({"type": "object", "properties": {}})


EFFECTS = ("read", "view", "write", "run")
MAX_RESULT_CHARS = 40_000  # about 10k tokens: a result past this is cut


@dataclass(frozen=True)
class ToolSpec:
    """One action a model may trigger.

    ``schema`` is the JSON Schema of the arguments (an object). ``needs_approval`` marks
    tools that change something or run code: the app asks the user before each call. ``group``
    names the family a tool belongs to (``graph``, ``work-items``...), which tool profiles use
    to choose what each engine is offered. ``effect`` is what a call changes: ``read``
    (nothing), ``view`` (what the user sees: the graph view, a window), ``write`` (files or
    stores) or ``run`` (runs code or jobs); left out, a tool that needs approval writes and any
    other reads (``side_effect``). ``max_chars`` bounds the text a call returns: more is cut,
    with a note telling the model to ask for less. ``live`` refines the schema from what is open now
    (e.g. the source's named queries as an enum); ``current_schema()`` is what a model is
    offered and what its arguments are checked against.
    """

    name: str
    description: str
    handler: Callable[..., Any]
    schema: Mapping[str, Any] = field(default=NO_ARGS)
    needs_approval: bool = False
    group: str = ""
    live: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None
    effect: str = ""
    max_chars: int = MAX_RESULT_CHARS

    def __post_init__(self) -> None:
        if self.effect and self.effect not in EFFECTS:
            raise ValueError(f"{self.name}: effect {self.effect!r} is not one of {EFFECTS}")
        if self.max_chars < 100:
            raise ValueError(f"{self.name}: max_chars must be at least 100")

    @property
    def side_effect(self) -> str:
        """``effect``, or what approval implies: ``write`` with it, ``read`` without."""
        return self.effect or ("write" if self.needs_approval else "read")

    def current_schema(self) -> Mapping[str, Any]:
        """The schema, refined by ``live`` (the static one if that fails)."""
        if self.live is None:
            return self.schema
        try:
            return self.live(self.schema)
        except Exception:  # noqa: BLE001 - a broken refinement must not hide the tool
            return self.schema


def grouped(group: str, specs: Iterable[ToolSpec]) -> list[ToolSpec]:
    """``specs`` marked as one group."""
    return [replace(s, group=group) for s in specs]


@dataclass(frozen=True)
class Picture:
    """A handler's result that is an image (e.g. the graph view): the bytes, their media type,
    and a line of text the model gets with it."""

    data: bytes
    media_type: str = "image/png"
    note: str = ""


class Later:
    """A handler's result that is not there yet (a person's answer, the end of a movement).

    A handler returns it at once and the host resolves it later, on the same thread. A transport
    that can reply later (``rpc.protocol``'s ``later``) sends the result when it comes; any
    other caller gets ``now``, a text that says how to ask again.
    """

    def __init__(self, now: str = "Not finished yet.") -> None:
        self.now = now
        self.done = False
        self._result: Any = None
        self._error = False
        self._callbacks: list[Callable[[Any, bool], None]] = []

    def resolve(self, result: Any, error: bool = False) -> None:
        """The result, once; ``error``: it is the reason the call failed. Later calls do
        nothing, so a time limit and an answer can both try."""
        if self.done:
            return
        self.done, self._result, self._error = True, result, error
        callbacks, self._callbacks = self._callbacks, []
        for call in callbacks:
            call(result, error)

    def then(self, call: Callable[[Any, bool], None]) -> None:
        """``call(result, error)`` when it is there (at once if it is)."""
        if self.done:
            call(self._result, self._error)
        else:
            self._callbacks.append(call)


@dataclass(frozen=True)
class ToolOutcome:
    """What the model is told: the result as text, whether it is an error, and any images
    (``(media type, base64 data)``; backends that cannot pass images get the text alone)."""

    content: str
    is_error: bool = False
    images: tuple[tuple[str, str], ...] = ()


_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list, tuple),
    "object": (dict, Mapping),
}


def check_args(schema: Mapping[str, Any], value: Any, path: str = "input") -> str | None:
    """Why ``value`` does not fit ``schema``, or None if it does.

    Covers what tool schemas here use: ``type``, ``properties``, ``required``,
    ``additionalProperties: false``, ``items``, ``enum``, ``minimum``. A model's arguments are
    untrusted (a streamed input can arrive truncated), so they are checked before a handler runs.
    """
    kind = schema.get("type")
    if kind is not None:
        ok = _JSON_TYPES.get(kind, (object,))
        if not isinstance(value, ok) or (kind in ("integer", "number") and isinstance(value, bool)):
            return f"{path}: expected {kind}, got {type(value).__name__}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: {value!r} is not one of {list(schema['enum'])}"
    if "minimum" in schema and isinstance(value, int | float) and value < schema["minimum"]:
        return f"{path}: {value} is below the minimum {schema['minimum']}"
    if isinstance(value, Mapping):
        props = schema.get("properties", {})
        for name in schema.get("required", ()):
            if name not in value:
                return f"{path}: missing {name!r}"
        if schema.get("additionalProperties") is False:
            extra = sorted(set(value) - set(props))
            if extra:
                return f"{path}: unexpected {', '.join(map(repr, extra))}"
        for name, sub in props.items():
            if name in value:
                problem = check_args(sub, value[name], f"{path}.{name}")
                if problem:
                    return problem
    if isinstance(value, list | tuple) and "items" in schema:
        for i, item in enumerate(value):
            problem = check_args(schema["items"], item, f"{path}[{i}]")
            if problem:
                return problem
    return None


def run_handler(spec: ToolSpec, args: Mapping[str, Any]) -> ToolOutcome:
    """Check ``args`` against the schema, call ``spec``'s handler with them; the result (or the
    problem) as an outcome. A result that comes later is reported as it stands now."""
    out = start_handler(spec, args)
    return ToolOutcome(out.now) if isinstance(out, Later) else out


def start_handler(spec: ToolSpec, args: Mapping[str, Any]) -> ToolOutcome | Later:
    """``run_handler`` for a caller that can wait: a handler's ``Later`` comes back as a
    ``Later`` that resolves with a ``ToolOutcome`` (unless the result is already there)."""
    problem = check_args(spec.current_schema(), args)
    if problem:
        return ToolOutcome(
            json.dumps({"INVALID_INPUT": problem, "input": args}, default=str), is_error=True
        )
    try:
        result = spec.handler(**dict(args))
    except Exception as exc:  # noqa: BLE001 - reported to the model, which can try again
        return ToolOutcome(f"{type(exc).__name__}: {exc}", is_error=True)
    if isinstance(result, Later):
        out, got = Later(result.now), []
        out.then(lambda outcome, _error: got.append(outcome))
        result.then(lambda value, error: out.resolve(_outcome(value, spec, error)))
        return got[0] if got else out  # it was there already
    return _outcome(result, spec)


def _outcome(result: Any, spec: ToolSpec, error: bool = False) -> ToolOutcome:
    if isinstance(result, Picture):
        data = base64.b64encode(result.data).decode("ascii")
        return ToolOutcome(result.note or "image", images=((result.media_type, data),))
    return ToolOutcome(bounded(as_text(result), spec.max_chars), is_error=error)


def bounded(text: str, max_chars: int) -> str:
    """``text``, cut to ``max_chars`` with a note saying so."""
    if len(text) <= max_chars:
        return text
    return (
        text[:max_chars] + f"\n[cut: the result has {len(text)} characters, {max_chars} shown. "
        "Ask for less: a limit, a page, fewer ids or a narrower query.]"
    )


def as_text(result: Any) -> str:
    if result is None:
        return "ok"
    if isinstance(result, str):
        return result
    return json.dumps(result, default=str, ensure_ascii=False)


class Tools(Protocol):
    """What a backend sees: the tool descriptions, and a way to call one by name."""

    @property
    def specs(self) -> Sequence[ToolSpec]: ...

    def call(self, name: str, args: Mapping[str, Any]) -> ToolOutcome: ...


class DirectTools:
    """Runs handlers in the calling thread, no approval. For scripts and tests."""

    def __init__(self, specs: Iterable[ToolSpec] = ()) -> None:
        self._specs = {s.name: s for s in specs}

    @property
    def specs(self) -> Sequence[ToolSpec]:
        return tuple(self._specs.values())

    def call(self, name: str, args: Mapping[str, Any]) -> ToolOutcome:
        spec = self._specs.get(name)
        if spec is None:
            return ToolOutcome(f"unknown tool {name!r}", is_error=True)
        return run_handler(spec, args)
