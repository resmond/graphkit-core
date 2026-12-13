"""A guided review's steps (no Qt): the claim, then its code, then the doubt, then the person's
verdict (D41). The order is so that agreement among models does not stop someone from looking.

``Steps`` follows one member at a time. The doubt opens only once the member's code has been on
the screen; where there is no code to show (no checkout, no file), it opens without, and says so.
The verdict is the person's at any step: nothing here gives or suggests one.
"""

from __future__ import annotations

CLAIM, CODE, DOUBT = "claim", "code", "doubt"


class Steps:
    def __init__(self) -> None:
        self.uid = ""
        self.no_code = ""  # why its code cannot be shown ("": it can)
        self.seen: set[str] = set()  # whose code was shown, while the app runs
        self._doubted = False

    def choose(self, uid: str | None, no_code: str = "") -> None:
        """Another member: the claim first. The same one keeps its step."""
        if (uid or "") != self.uid:
            self.uid, self._doubted = uid or "", False
        self.no_code = no_code

    def code_shown(self, uid: str) -> None:
        self.seen.add(uid)

    def show_doubt(self, on: bool = True) -> bool:
        """Open or fold the doubt; False when it is not its turn yet."""
        self._doubted = on and self.may_doubt
        return self._doubted

    @property
    def may_doubt(self) -> bool:
        return bool(self.uid) and (self.uid in self.seen or bool(self.no_code))

    @property
    def step(self) -> str:
        if self._doubted:
            return DOUBT
        return CODE if self.uid in self.seen else CLAIM

    @property
    def why_not(self) -> str:
        """Why the doubt cannot be opened now ("": it can)."""
        return "" if self.may_doubt else "First look at its code: Show code"
