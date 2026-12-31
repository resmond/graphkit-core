"""The words a rule may use about a component (the term sheet, phase 1: arranging attention and
room). Closed lists: what a description, an event, a value or a verb may say. WAI-ARIA's words
are borrowed where it has them, as vocabulary only.
"""

from __future__ import annotations

# ---- what sort of thing it is (WAI-ARIA 1.2 roles, the ones in use)
ROLES = (
    "region",
    "toolbar",
    "menubar",
    "group",
    "dialog",
    "status",
    "alert",
    "log",
    "tooltip",
    "tree",
    "treeitem",
    "listbox",
    "option",
    "tab",
    "tabpanel",
    "note",
    "figure",
    "button",
    "checkbox",
    "textbox",
    "menuitem",
    "slider",
)

# ---- how much of it shows, lowest first.
# hidden: not in the window at all. away: out of sight but kept whole and due back. strip: one
# line, a bar or an icon. small: a small form that stays. open: open until closed. full: open
# with everything, such as its editor.
HIDDEN, AWAY, STRIP, SMALL, OPEN, FULL = LEVELS = (
    "hidden",
    "away",
    "strip",
    "small",
    "open",
    "full",
)
# ---- how strongly a component stands out (and only that)
LOW, MEDIUM, HIGH = ATTENTION = ("low", "medium", "high")
# ---- how it is held in the window
DOCKED, FLOATING, OWN_WINDOW = STANDS = ("docked", "floating", "own window")
# ---- what it opens on
# arrival: something arrives in it (a page an agent publishes); one that leaves it out stays as it
# is, and a sign says that something waits there (the owner, 2026-12-27)
ON_POINTER, ON_KEY, ON_PRESS, ON_SCRIPT, ON_ARRIVAL = OPENS_ON = (
    "pointer",
    "key",
    "press",
    "script",
    "arrival",
)

# ---- of what opens on a resting pointer: its own parts on which resting does not open it
OWN_PARTS = ("buttons",)
# ---- what a component that floats over the work does while it is in the way (D105, D106). Never
# "gives way" here: that is an operation of the engine, which shrinks a component
STAYS_IN_FRONT, SHOWS_BEHIND, LIES_BEHIND = IN_THE_WAY = (
    "stays in front",
    "lets what is behind show through",
    "lies behind the boxes",
)

# ---- who set a value, and what lets go of one the person set
RULE, SCRIPT, AGENT, HAND = SET_BY = ("rule", "script", "agent", "hand")
ACTIVITY_ENDS, WORK_MOVES_ON, ASKED_AGAIN, LET_GO = UNTIL = (
    "the activity ends",  # typing, a draft
    "the work moves on",  # something asked for
    "asked again",  # something moved, sized or folded, until the person changes it
    "let go",  # a pin
)
LETS_GO = "when the work moves on"  # what a component declares of what is asked for in it

# ---- the terms worked out as bands over a number, each lowest first
ROOM, AMOUNT, COVERED, POINTER = "room", "amount", "covered", "pointer"
NONE, TIGHT, ENOUGH, SPARE = ("none", "tight", "enough", "spare")
BANDS = {
    ROOM: (NONE, TIGHT, ENOUGH, SPARE),  # against its least and wished size
    AMOUNT: ("none", "few", "many", "overflow"),  # how much it holds against what fits
    COVERED: ("no", "partly", "mostly"),  # how much of it lies under something else
    POINTER: ("on", "near", "away"),  # where the pointer is from it
}

# ---- the terms a verb can set on a component
SHOWING, ATTENDING, AT, STANDING, SIZE, ZOOM, SHOWN_THROUGH = TERMS = (
    "showing",
    "attention",
    "at",
    "stands",
    "size",
    "zoom",
    "shows through",  # how much of what lies behind it shows through, 0 to 1
)

# ---- verbs: Qt's own as they are, then ours
QT_VERBS = (
    "press",
    "toggle",
    "set focus",
    "scroll",
    "increase",
    "decrease",
    "next page",
    "previous page",
    "show menu",
)
SHOW, ATTEND, RAISE, PLACE, STAND, SIZE_TO, ZOOM_TO, SHOW_THROUGH, SAY = (
    "show",
    "attend",
    "raise",
    "place",
    "stand",
    "size",
    "zoom",
    "show through",
    "say",
)
VERBS = (
    *QT_VERBS,
    SHOW,
    ATTEND,
    RAISE,
    PLACE,
    STAND,
    SIZE_TO,
    ZOOM_TO,
    SHOW_THROUGH,
    "order",
    "fit",
    "mark",
    SAY,
    "enable",
    "point",
    "send",
    "set",
    "clear",
    "hold",
    "record",
    "restore",
    "refresh",
    "start",
    "pause",
    "resume",
    "stop",
    "wait",
)
CLEAR = "clear"  # of a sign: nothing waits any more
WORK = "work"  # no verb for a host: an operation gives it, and the engine moves the work there
WAITING, REFUSED = SIGNS = ("waiting", "refused")  # what is said of a change that was not made
SETS = {
    SHOW: SHOWING,
    ATTEND: ATTENDING,
    PLACE: AT,
    STAND: STANDING,
    SIZE_TO: SIZE,
    ZOOM_TO: ZOOM,
    SHOW_THROUGH: SHOWN_THROUGH,
}

# ---- events: what happened, in which component, by whom, through what
PRESS, RELEASE, KEY, WHEEL, DRAG, DROP, PASTE, SAID = ACTS = (
    "press",
    "release",
    "key",
    "wheel",
    "drag",
    "drop",
    "paste",
    "said",
)
WORK_ACTS = (PRESS, KEY, DRAG, DROP, PASTE)  # acts that are work in a component's content
ASKED = "asked"  # the person, a script or an agent asks for a component
ENTERS, LEAVES, RESTS = POINTER_EVENTS = ("enters", "leaves", "rests")
OPENED, CLOSED, MOVED, RESIZED, GOT_FOCUS, LOST_FOCUS = COMPONENT_EVENTS = (
    "opened",
    "closed",
    "moved",
    "resized",
    "got the focus",
    "lost the focus",
)
PICKED = "picked"  # what is current or selected in a component changed
CHANGED, SAVED, ARRIVED, GONE, FAILED = CONTENT_EVENTS = (
    "changed",  # with a term: a standing choice, speaking, who leads
    "saved",
    "arrived",
    "gone",
    "failed",
)
STARTED, STEP_REACHED, PAUSED, STOPPED = SCRIPT_EVENTS = (
    "started",
    "step reached",
    "paused",
    "stopped",
)
SETTLED = "settled"  # a glide has ended
EVENTS = (
    *ACTS,
    ASKED,
    *POINTER_EVENTS,
    *COMPONENT_EVENTS,
    PICKED,
    *CONTENT_EVENTS,
    *SCRIPT_EVENTS,
    SETTLED,
)
THROUGH = ("pointer", "wheel", "key", "voice", "clipboard")
ONE, NO_ONE, SEVERAL = COUNTS = ("one", "none", "several")  # how many are picked
# a component's own controls: a press on one is told as that, not as work in the component
CONTROLS = ("close", "float", "shrink")

# ---- the situation
IDLE, POINTING, TYPING, DRAGGING, PICKING = HOWS = (
    "idle",
    "pointing",
    "typing",
    "dragging",
    "picking",
)
# (the last is not named WAITING: that is the sign of something that waits, above)
PERSON, AN_AGENT, PLAYING, SCRIPT_PAUSED, SCRIPT_WAITING = LEADS = (
    "person",
    "agent",
    "script: playing",
    "script: paused",
    "script: waiting",
)


def above(level: str, other: str) -> bool:
    """Whether ``level`` shows more than ``other``."""
    return LEVELS.index(level) > LEVELS.index(other)
