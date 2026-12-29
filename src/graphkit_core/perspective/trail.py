"""The trail: the operations of a session on the view, in order, each with the state it left.

Every call of the view's tool surface (show, expand, query, select, use a perspective, turn
the view, frame) is a **step**: its name and arguments, the selection, and a snapshot of the
perspective (its dict form, camera included) after it ran. Going **back** drops the last steps
and returns the snapshot to restore. The end of a trail is kept by saving the perspective it
reached (``PerspectiveStore.save``).

Going back restores how the graph is shown (the perspective, the camera and the selection),
not which nodes are loaded: those come from the source and are fetched again on request.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from graphkit_core.components import words as W

LIMIT = 200  # steps kept; older ones drop off

# Who made a step (``Step.by``): the person at the view, a model in the app's chat, an agent
# from outside the app (the editor link or the MCP bridge), or a guide script the person runs.
PERSON, CHAT, AGENT, SCRIPT = "", "chat", "agent", "script"
BY_INITIATOR = {"user": PERSON, "agent": AGENT, "host-agent": AGENT}  # rpc.protocol's names
# the same four in the words of a component's door (``components.words.SET_BY``), and back
ASKS_AS = {PERSON: W.HAND, CHAT: W.AGENT, AGENT: W.AGENT, SCRIPT: W.SCRIPT}
STEP_BY = {W.HAND: PERSON, W.AGENT: AGENT, W.SCRIPT: SCRIPT, W.RULE: PERSON}


def by_initiator(initiator: str | None) -> str:
    """How the trail marks a step made by a link call from ``initiator`` (unknown: an agent)."""
    return BY_INITIATOR.get(initiator or "user", AGENT)


def asks_as(by: str) -> str:
    """Who the maker of a step is when it asks something of a component: the person's hand, an
    agent (the chat's model too) or a script."""
    return ASKS_AS[by]


def step_by(asker: str) -> str:
    """How the trail marks a step that follows from an ask at a component's door (a press a
    script or an agent made): what a rule does there follows from the person's own act."""
    return STEP_BY[asker]


@dataclass(frozen=True)
class Step:
    op: str
    args: Mapping[str, Any] = field(default_factory=dict)
    selected: tuple[str, ...] = ()
    perspective: Mapping[str, Any] | None = None  # dict form after the step; None: no perspective
    at: str = ""  # ISO time, UTC
    by: str = ""  # who made it: PERSON, CHAT, AGENT or SCRIPT (D35, D90)

    def describe(self) -> dict[str, Any]:
        """A short form for people and models: what ran, on what, and what perspective held."""
        out: dict[str, Any] = {"op": self.op, "args": dict(self.args), "at": self.at}
        if self.by:
            out["by"] = self.by
        if self.selected:
            out["selected"] = list(self.selected[:10]) + (
                ["..."] if len(self.selected) > 10 else []
            )
        if self.perspective is not None:
            out["perspective"] = self.perspective.get("name")
            cam = self.perspective.get("camera")
            if cam:
                out["camera"] = cam
        return out


# a step in plain words, by its operation; {..} are its arguments
SAID = {
    "show": "Show nodes",
    "query": "The query {name}",
    "expand": "Expand",
    "select": "The selection",
    "frame": "Bring nodes into view",
    "fit_all": "Fit graph",
    "follow": "Follow a node",
    "packed": "Pack nodes together",
    "show_text": "Show text",
    "hide_text": "Hide text",
    "viewpoint": "The viewpoint {name}",
    "pivot": "Turn the view",
    "tune": "A setting ({path})",
    "walk": "A step of the walk",
}


def in_words(step: Step) -> str:
    """What a step did, in the words the person knows it by, and not the operation's name."""
    args = step.args
    if step.op == "use":
        name = args.get("perspective")
        return f"The view {name}" if name else "Leave the view"
    if step.op == "rule_set":
        return f"Show as {args['name']}" if args.get("name") else "Show without rules"
    if step.op == "follow_changes":
        return "Follow changes" if args.get("on", True) else "Follow changes, off"
    try:
        return SAID[step.op].format(**args)
    except KeyError:
        return step.op.replace("_", " ").capitalize()


def undone(step: Step, seen: bool) -> str:
    """What going back over ``step`` did, said to the person. ``seen``: whether the view, the
    camera or the selection is another now; what a step loaded or set stays."""
    said = f"Undid \u201c{in_words(step)}\u201d."
    return said if seen else f"{said} The view looks the same."


class Trail:
    def __init__(self, limit: int = LIMIT) -> None:
        self.limit = limit
        self._steps: list[Step] = []
        self._listeners: list[Callable[[Step | None], None]] = []

    def subscribe(self, callback: Callable[[Step | None], None]) -> Callable[[], None]:
        """Call ``callback(last step)`` after every step and every going back (None: the trail
        is empty). Returns a function that unsubscribes."""
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback) if callback in self._listeners else None

    def _tell(self) -> None:
        last = self._steps[-1] if self._steps else None
        for callback in list(self._listeners):
            callback(last)

    @property
    def steps(self) -> Sequence[Step]:
        return tuple(self._steps)

    def __len__(self) -> int:
        return len(self._steps)

    def record(
        self,
        op: str,
        args: Mapping[str, Any] | None = None,
        selected: Sequence[str] = (),
        perspective: Mapping[str, Any] | None = None,
        by: str = "",
    ) -> Step:
        step = Step(
            op,
            dict(args or {}),
            tuple(selected),
            perspective,
            datetime.now(UTC).isoformat(timespec="seconds"),
            by,
        )
        self._steps.append(step)
        del self._steps[: max(0, len(self._steps) - self.limit)]
        self._tell()
        return step

    def back(self, steps: int = 1) -> Step | None:
        """Drop the last ``steps`` steps; the step now last (the state to restore), or None
        when the trail is now empty (nothing to restore: no perspective)."""
        if steps < 1:
            raise ValueError("steps: 1 or more")
        if steps > len(self._steps):
            raise ValueError(f"the trail has only {len(self._steps)} steps")
        del self._steps[len(self._steps) - steps :]
        self._tell()
        return self._steps[-1] if self._steps else None

    def clear(self) -> None:
        self._steps.clear()

    def describe(self, limit: int = 20) -> list[dict[str, Any]]:
        """The last ``limit`` steps, oldest first, numbered from the start of the trail."""
        first = max(0, len(self._steps) - limit)
        return [{"step": first + i + 1, **s.describe()} for i, s in enumerate(self._steps[first:])]
