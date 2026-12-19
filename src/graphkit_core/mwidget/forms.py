"""Form ladders: the smaller forms a panel turns into as it is given less room (no Qt).

The size handshake's first real case (the owner, 2026-12-19, after the content-anchor scriptlet):
a panel says, from the room it has and what it is doing, which of its parts show and how many lines
each gets, and the smallest room in which it still does its job. The desk, and later a request
and a response between the layout and the panel, can ask it before making a panel smaller than
that. Intent only: lines and parts, never pixels or colours (the host measures a line).

**The console's ladder** (the owner's words: "a single line of input and three lines of output as
a significant milestone"):

1. **full**: as it always was (the input above, the output below, the person's own split);
2. **constrained, nothing run yet**: only the input line; the results appear once there are any;
3. **constrained, after a run**: one input line and the output in the rest;
4. **constrained, while running** (or after a run made while constrained, until the panel is
   clicked): the input slides up and hides; the output takes its line;
5. **below useful** (fewer than ``CONSOLE_LEAST`` lines): its content-anchor alone - the input
   line when idle, the latest output line while running.

Its **content-anchor** (what stays in view as it shrinks): the input line when idle, the latest
output while running.
"""

from __future__ import annotations

from dataclasses import dataclass

CONSOLE_INPUT_LINES = 1
CONSOLE_OUTPUT_LINES = 3
# the milestone: its smallest useful room
CONSOLE_LEAST = CONSOLE_INPUT_LINES + CONSOLE_OUTPUT_LINES
CONSOLE_FULL = 12  # lines at which it is "full" (about its docked height at the standard layout; a
# guess to try: below it the console counts as constrained)

ALL = -1  # output lines: every line the room gives (the full form)


@dataclass(frozen=True)
class Form:
    """Which parts show and how many lines each takes."""

    name: str  # full, empty, after-run, running, below-useful
    input: bool  # the input line shows
    output_lines: int  # 0: the output is hidden; ALL: the full form's own split
    useful: bool  # the panel can still do its job in this room
    anchor: str  # its content-anchor now: "input" or "latest output"


@dataclass
class ConsoleState:
    """What the console has done, as far as its form is concerned."""

    ran: bool = False  # anything run since it opened
    running: bool = False
    input_hidden: bool = False  # slid up after a run made while constrained; a click brings it back

    def start(self, constrained: bool) -> None:
        """A run begins: while constrained, the input slides up."""
        self.ran, self.running = True, True
        self.input_hidden = self.input_hidden or constrained

    def finish(self) -> None:
        """A run ends: the input stays hidden until the panel is clicked."""
        self.running = False

    def clicked(self) -> None:
        self.input_hidden = False


def anchor(state: ConsoleState) -> str:
    """The console's content-anchor: the latest output while running, else the input line."""
    return "latest output" if state.running else "input"


def console_form(lines: float, state: ConsoleState, full: float = CONSOLE_FULL) -> Form:
    """The console's form in ``lines`` lines of room (``full``: the room at which it is full)."""
    a = anchor(state)
    if lines >= full:
        return Form("full", True, ALL, True, a)
    if lines < CONSOLE_LEAST:  # its content-anchor alone; an input slid away stays away
        if not (state.running or state.input_hidden):
            return Form("below-useful", True, 0, False, a)
        return Form("below-useful", False, max(1, int(lines)), False, "latest output")
    if not state.ran:
        return Form("empty", True, 0, True, a)
    if state.running or state.input_hidden:
        return Form("running", False, int(lines), True, a)
    return Form("after-run", True, int(lines) - CONSOLE_INPUT_LINES, True, a)


def least_lines(panel: str) -> int | None:
    """The smallest room, in lines, in which a panel still does its job (None: not known yet)."""
    return {"console": CONSOLE_LEAST}.get(panel)
