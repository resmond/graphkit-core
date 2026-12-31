"""Design values for panels, without Qt (qt-graphkit D69): one table every look is drawn from.

In the spirit of ``perspective.palette`` (named colours, each with the roles it plays): colours are
named by **role** (surface, border, text, accent, the signal roles mark, info, ok, error ...,
the agent's own: ``agent`` when it talks and points, ``hearing`` an open microphone, ``working``
while it thinks; and ``selected``, the graph's selection yellow) for three **schemes** (dark,
medium: a gray between the two, light), beside corner radii by kind (``RADII``, ``radius``),
border widths, a spacing scale, shadow depths (elevation), a type scale, motion, two densities
and a family accent per kind of panel (taken from the palette's swatches, so a palette file
recolours them too). The style sheet generators turn them into Qt style sheet text (plain
strings: a host only applies them):

- ``chrome_qss``: a panel's frame, title bar, section headers, grips and drop marks;
- ``content_qss``: the widgets inside a panel, with the same hover, pressed and keyboard focus
  looks everywhere (scoped to panels, so a host's own widgets elsewhere are left alone);
- ``app_qss``: menus, tooltips and the window's bars;
- ``controls_qss``: buttons, drop-down lists, tick boxes, the same in panels, cards and dialogs.

How the values are used is said in qt-graphkit's ``docs/style-guide.md`` (D79): dark first, blue is
chosen, amber is "look here", what can be pressed looks raised, one shade for all panels.

**Tones**: attention named by scheme. ``TONES`` is one reference mapping (the owner's, for the
review of 2026-12-18; no longer the usual look, D79): low recedes into the dark, medium (in the
talk) sits in the gray between, high (the focus) comes forward in the light. A theme may draw the
three levels with any colours and contrast; panels only know low, medium and high.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from graphkit_core.perspective.palette import palette

SCHEMES = ("dark", "medium", "light")

COLOURS: dict[str, dict[str, str]] = {
    "dark": {
        "window": "#131312", "surface": "#1c1c1b", "surface-raised": "#262625",
        "input": "#242423", "border": "#2d2d2b", "border-strong": "#41403e",
        "control-edge": "#7c7b77",
        "text": "#d9d8d5", "text-dim": "#9a9995", "title": "#f2f1ee", "accent": "#6d9bf1",
        "accent-soft": "#25324d", "accent-text": "#a9c4f8", "warn": "#ebcb8b",
        "danger": "#e5484d", "hover": "#292928", "pressed": "#333331", "subject": "#6d9bf1",
        "related": "#26324a", "faded": "#6a6966", "canvas": "#181817",
        "mark": "#e0a43a", "on-mark": "#111111", "info": "#6d9bf1", "ok": "#7fc28a",
        "error": "#ff8a7a", "agent": "#ff9f1c", "hearing": "#e5484d", "working": "#4c9be8",
        "selected": "#fecf2a",
    },
    "medium": {
        "window": "#353433", "surface": "#454442", "surface-raised": "#504f4d",
        "input": "#3c3b39", "border": "#5f5e5b", "border-strong": "#7b7a76",
        "control-edge": "#a8a7a3",
        "text": "#efeeeb", "text-dim": "#cbcac6", "title": "#ffffff", "accent": "#9dbcf7",
        "accent-soft": "#3c4f75", "accent-text": "#d3e1fd", "warn": "#f5d78e",
        "danger": "#ff7b7b", "hover": "#5a5957", "pressed": "#686764", "subject": "#9dbcf7",
        "related": "#45526b", "faded": "#8f8e8a", "canvas": "#3a3937",
        "mark": "#f0b85a", "on-mark": "#111111", "info": "#9dbcf7", "ok": "#9ad4a4",
        "error": "#ffa595", "agent": "#ffb347", "hearing": "#ff7b7b", "working": "#7db6ef",
        "selected": "#fecf2a",
    },
    "light": {
        "window": "#f0efed", "surface": "#fcfcfb", "surface-raised": "#f5f4f2",
        "input": "#ffffff", "border": "#e4e3e0", "border-strong": "#d0cfcb",
        "control-edge": "#878682",
        "text": "#2a2a29", "text-dim": "#6b6a67", "title": "#1a1a19", "accent": "#2f6bd8",
        "accent-soft": "#e3ebfb", "accent-text": "#1f56b8", "warn": "#8a5a00",
        "danger": "#c4302b", "hover": "#f1f0ee", "pressed": "#e6e5e2", "subject": "#2f6bd8",
        "related": "#e3ebfa", "faded": "#a9a8a4", "canvas": "#f7f7f5",
        "mark": "#946000", "on-mark": "#ffffff", "info": "#1f56b8", "ok": "#2a743e",
        "error": "#c4302b", "agent": "#b65800", "hearing": "#c4302b", "working": "#1f6fc0",
        "selected": "#c99a00",
    },
}  # fmt: skip

# a button that can be pressed looks raised (qt-graphkit D79): a dark outline, a light line along
# its top edge, a fill from lighter to darker, a darker lower edge; under the pointer the same but
# clearly lighter; pressed, sunk in. The first two: (light, top, bottom, low)
BUTTON: dict[str, dict[str, tuple[str, ...]]] = {
    "dark": {
        "edge": ("#0c0c0b",), "rest": ("#5e5d5a", "#434240", "#343331", "#2b2a29"),
        "hover": ("#82817c", "#5a5956", "#484745", "#383735"),
        "sunk": ("#1b1b1a", "#262524", "#2c2b2a"),
    },
    "medium": {
        "edge": ("#2b2a29",), "rest": ("#8d8c88", "#6b6a67", "#595856", "#4b4a48"),
        "hover": ("#a9a8a4", "#807f7b", "#6e6d6a", "#5b5a58"),
        "sunk": ("#383736", "#434240", "#494846"),
    },
    "light": {
        "edge": ("#c3c2be",), "rest": ("#ffffff", "#fdfdfc", "#eeedea", "#e0dfdb"),
        "hover": ("#ffffff", "#ffffff", "#fafaf8", "#cfcec9"),
        "sunk": ("#d2d1cd", "#dddcd8", "#e4e3e0"),
    },
}  # fmt: skip

# corner radii by kind; "pill" is more than half of any height (Qt draws it as a half circle)
RADII = {"tiny": 3, "small": 4, "medium": 6, "large": 8, "xlarge": 10, "pill": 999}
RADIUS, RADIUS_SMALL = RADII["medium"], RADII["small"]
BORDER = {"thin": 1, "thick": 2}  # line widths
SPACE = (4, 8, 12, 16)
STEP = 28  # px: what belongs to a label stands this far in under it, everywhere
ELEVATION = {0: (0, 0, 0), 1: (18, 4, 90), 2: (30, 8, 140)}  # level: (blur, y offset, alpha)
# each kind of text, against the one base size: bar: the bars at the window's top and bottom, with
# their messages
TYPE = {"bar": 1.3, "title": 1.15, "body": 1.0, "small": 0.85, "mono": 0.95}
MOTION_MS = {"on": 220, "reduced": 0}
# What else moves, and for how long. D89 set the one glide above for the desk. The lengths here
# were looked at in live reviews (the speaking box's travel, which a pace then stretches) or grew
# with them (unfolding, fading). They are named here, so that no widget keeps a length of its own;
# whether they join the desk's one length is open. None of them runs with "reduced motion".
LENGTHS_MS = {
    "box travels": 450,  # a short way of the speaking box, and of the pointer; a pace stretches it
    "options unfold": 260,
    "scriptpath unfolds": 200,
    "scriptpath fades": 180,  # to see-through and back
    "veil fades": 260,  # over what is not referred to, from step to step
    "tick is seen": 300,  # before its label goes
    "light flashes": 350,  # around a target that is pressed
}
# How often something is looked at again (the arranger's ``every``)
LOOKS_MS = {
    "target": 100,  # where what is pointed at is now
    "scriptpath": 60,  # where the mouse is
    "scriptpath covers": 400,  # and what lies under it
    "zones": 1000,  # the window, while the quiet zones are shown
}
DENSITY = {"comfortable": 1.0, "compact": 0.6}  # multiplies padding and spacing

# a family accent per kind of panel: a palette swatch's name (a palette file recolours it)
FAMILY_SWATCH = {
    "graph": "azure",
    "work": "green",
    "talk": "teal",
    "review": "amber",
    "code": "violet",
    "tools": "orange",
}

TONES = {"low": "dark", "medium": "medium", "high": "light"}
TONE_LOW_OPACITY = 0.8  # with tones the dark already says "low": a lighter fade
SIGNS = Path(__file__).parent / "signs"  # the small pictures a style sheet names by file


@dataclass(frozen=True)
class Attention:
    opacity: float
    title: str  # a colour role
    border: str  # a colour role
    elevation: int


ATTENTION_LOOK = {
    "low": Attention(1.0, "text-dim", "border", 0),
    "medium": Attention(1.0, "title", "border", 1),
    "high": Attention(1.0, "title", "accent", 2),
}


@dataclass(frozen=True)
class PathLook:
    """How much colour the path through a script has (qt-graphkit D99); each a share, 0 to 1."""

    line: float = 0.0  # the steps' edges, the lanes' names and lines
    disc: float = 0.0  # the ground of the steps
    lane: float = 0.0  # the ground of the lanes
    bar: float = 0.0  # the ground of the title bar
    moves: float = 0.0  # the button that goes on
    # the speaking box in the main window (D103): its ground, and the line to what it speaks of
    box: float = 0.0
    pointing: float = 0.6
    thick: float = 2.0  # px, that line


# "plain" has none. The others are one round of a search (D103): the look that was picked last in
# the middle, and one small step to either side. When a person picks an end, it becomes the middle.
PATH_LOOKS = {
    "plain": PathLook(),
    "calmer": PathLook(0.9, 0.75, 0.09, 0.28, 0.75, box=0.05, pointing=0.7, thick=2.0),
    "rich": PathLook(1.0, 0.95, 0.14, 0.38, 0.9, box=0.1, pointing=0.85, thick=3.0),
    "stronger": PathLook(1.0, 1.0, 0.2, 0.5, 1.0, box=0.16, pointing=1.0, thick=4.0),
}
# those a person can choose from, with their names, and the one to begin with
PATH_CHOICES = (("calmer", "Calmer"), ("rich", "Rich"), ("stronger", "Stronger"))
PATH_LOOK = "rich"
# who acts at a step, by lane, and what is done: swatches of the palette
PATH_SWATCH = {"guide": "teal", "person": "violet", "done": "green"}


@dataclass(frozen=True)
class StripLook:
    """The control strip of the scriptpath card and what it lies on (qt-graphkit D104). ``swatch``:
    its colour; the others are shares of it, 0 to 1."""

    swatch: str
    band: float  # the ground that the strip lies on
    box: float  # the strip
    line: float  # its edge
    button: float  # the buttons' ground


# blue was picked of five (D105)
STRIP = StripLook("azure", band=0.16, box=0.3, line=0.8, button=0.45)

# an emblem (``graphkit_core.emblems``): a letter in a rounded box on a thing a note or an answer
# is about. It was a circle with a pale ground; after the live review of selecting nodes
# (2026-12-31) it is the guide's own: an amber letter on a dark ground with an amber edge, the same
# in every scheme, a rounded box, and 15% smaller than it was
EMBLEM = {
    "ground": COLOURS["dark"]["surface"],
    "ink": COLOURS["dark"]["agent"],
    "edge": COLOURS["dark"]["agent"],
}
EMBLEM_TEXT = 1.75 * 0.85  # its letter, against the window's text
EMBLEM_EM = 1.5  # the box, against the height of its letter
EMBLEM_CORNER = "medium"  # of RADII: how round its corners are


def path_look(name: object) -> str:
    """``name`` if it can be chosen, else the one to begin with."""
    return name if any(name == key for key, _ in PATH_CHOICES) else PATH_LOOK


def path_colour(what: str, scheme: str) -> str:
    """The colour of a lane or of what is done, strong enough to be read on this scheme's cards."""
    return swatch_colour(PATH_SWATCH[what], scheme)


def swatch_colour(name: str, scheme: str) -> str:
    """A swatch of the palette, strong enough to be read on this scheme's cards."""
    lighter = {"dark": 0.35, "medium": 0.5, "light": 0.0}[scheme_of(scheme)]
    plain = (palette().hex_of(name) or colour(scheme, "text")).lstrip("#")
    parts = (int(plain[i : i + 2], 16) for i in (0, 2, 4))
    return "#" + "".join(f"{round(x + (255 - x) * lighter):02x}" for x in parts)


def scheme_of(name: str) -> str:
    return name if name in COLOURS else "dark"


def colour(scheme: str, role: str) -> str:
    return COLOURS[scheme_of(scheme)][role]


def family(name: str) -> str:
    """A family's accent colour ("" for none)."""
    swatch = FAMILY_SWATCH.get(name)
    if not swatch:
        return ""
    return palette().hex_of(swatch) or ""


def tone(theme: dict[str, str], attention: str) -> str:
    """The scheme a surface wears: its attention's tone, or the desk's one scheme (``theme`` is
    ``Desk.theme``)."""
    if theme.get("tone") == "attention":
        return TONES.get(attention, scheme_of(theme.get("scheme", "dark")))
    return scheme_of(theme.get("scheme", "dark"))


def opacity(theme: dict[str, str], attention: str) -> float:
    """How opaque a surface is drawn at this attention."""
    if attention == "low" and theme.get("tone") == "attention":
        return TONE_LOW_OPACITY
    return ATTENTION_LOOK[attention].opacity


# an emphasis (``desk.EMPHASIS``: intent's word) drawn by a colour role (presentation's)
EMPHASIS_ROLE = {"subject": "subject", "related": "related", "faded": "faded", "plain": "text"}


def emphasis_colour(scheme: str, emphasis: str) -> str:
    """The colour an item of this emphasis is marked with, in this scheme."""
    return colour(scheme, EMPHASIS_ROLE[emphasis])


def radius(kind: str, zoom: float = 1.0) -> int:
    """A corner radius of this kind (``RADII``), scaled by a zoom (a card drawn larger)."""
    r = RADII[kind]
    return r if kind == "pill" else max(1, round(r * zoom))


def rgba_of(hex_colour: str, alpha: int) -> tuple[int, int, int, int]:
    """(r, g, b, alpha) of a #rrggbb colour, for a host's colour type."""
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return r, g, b, alpha


def rgba(hex_colour: str, alpha: int) -> str:
    """A #rrggbb colour with an alpha (0-255), as style sheet text ``rgba(r, g, b, a)``."""
    return "rgba({}, {}, {}, {})".format(*rgba_of(hex_colour, alpha))


def px(base_px: int, kind: str) -> int:
    return round(base_px * TYPE[kind])


def space(step: int, density: str = "comfortable") -> int:
    """A step of the spacing scale (0-3), shrunk for compact."""
    return max(1, round(SPACE[step] * DENSITY.get(density, 1.0)))


def shadow(level: int, scheme: str = "dark") -> tuple[int, int, int]:
    """(blur, y offset, alpha) for an elevation; lighter shadows on lighter schemes."""
    blur, dy, alpha = ELEVATION.get(level, ELEVATION[0])
    return blur, dy, alpha if scheme_of(scheme) == "dark" else alpha // 2


def mix(a: str, b: str, t: float) -> str:
    """``a`` with ``t`` of ``b`` mixed in (#rrggbb)."""
    pa = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb, strict=True))


def qt_roles(scheme: str) -> dict[str, str]:
    """A colour for each of Qt's palette roles, by its name there: what no style sheet reaches is
    drawn from this table too, whatever the desktop's own colours are (qt-graphkit D79)."""
    c = COLOURS[scheme_of(scheme)]
    return {
        "Window": c["surface"], "WindowText": c["text"], "Base": c["input"],
        "AlternateBase": c["surface-raised"], "Text": c["text"], "Button": c["surface-raised"],
        "ButtonText": c["text"], "BrightText": c["title"], "ToolTipBase": c["surface-raised"],
        "ToolTipText": c["text"], "PlaceholderText": c["text-dim"], "Link": c["accent-text"],
        "LinkVisited": c["accent-text"], "Highlight": c["accent-soft"],
        "HighlightedText": c["accent-text"], "Light": c["border-strong"], "Midlight": c["hover"],
        "Mid": c["border-strong"], "Dark": c["border"], "Shadow": c["window"],
        "Accent": c["accent"],
    }  # fmt: skip


def _fill(*stops: tuple[float, str]) -> str:
    said = ", ".join(f"stop:{at} {colour}" for at, colour in stops)
    return f"qlineargradient(x1:0, y1:0, x2:0, y2:1, {said})"


def raised(scheme: str, state: str = "rest") -> str:
    """A button's fill, as style sheet text: ``rest``, ``hover`` or ``sunk`` (pressed)."""
    values = BUTTON[scheme_of(scheme)][state]
    if state == "sunk":
        return _fill(*zip((0, 0.12, 1), values, strict=True))
    line, top, bottom, low = values
    return _fill((0, line), (0.055, line), (0.06, top), (0.94, bottom), (0.945, low), (1, low))


def sign(name: str, scheme: str) -> str:
    """The file of a small picture for a style sheet (``down``, ``tick``, ``dot``)."""
    kind = "light" if scheme_of(scheme) == "light" else "dark"
    return (SIGNS / f"{name}-{kind}.svg").as_posix()


def button_qss(scheme: str, names: str, k: float = 1.0) -> str:
    """The six states of a button (qt-graphkit ``docs/style-guide.md``) for these selectors, a
    comma between them; ``k`` scales the sizes."""
    c, thin = COLOURS[scheme_of(scheme)], BORDER["thin"]
    each = [n.strip() for n in names.split(",")]

    def at(state: str) -> str:
        return ", ".join(n + state for n in each)

    s0, s1 = max(1, round(SPACE[0] * k)), max(1, round(SPACE[1] * k))
    return f"""
{at("")} {{ background: {raised(scheme)}; color: {c["text"]};
  border: {thin}px solid {BUTTON[scheme_of(scheme)]["edge"][0]};
  border-radius: {radius("small", k)}px; padding: {s0}px {s1}px; }}
{at(":hover")} {{ background: {raised(scheme, "hover")}; color: {c["title"]}; }}
{at(":focus")} {{ border-color: {c["accent"]}; }}
{at(":pressed")} {{ background: {raised(scheme, "sunk")}; color: {c["text-dim"]}; }}
{at(":checked")} {{ background: {c["accent-soft"]}; color: {c["accent-text"]};
  border-color: {c["accent"]}; }}
{at(":disabled")} {{ background: {c["surface-raised"]}; color: {c["faded"]};
  border-color: {c["border"]}; }}
"""


def controls_qss(scheme: str = "dark", within: str = "", k: float = 1.0) -> str:
    """What is pressed, chosen or ticked, the same in panels, cards and dialogs: raised buttons
    and drop-down lists, tick boxes and round choices with an edge that is seen. ``within``: a
    selector they stand in; ``k`` scales their sizes."""
    c, thin = COLOURS[scheme_of(scheme)], BORDER["thin"]
    w = f"{within} " if within else ""
    box, arrow = round(14 * k), round(12 * k)
    boxes = ", ".join(
        f"{w}{x}::indicator" for x in ("QCheckBox", "QTreeView", "QListView", "QGroupBox")
    )

    def on(state: str) -> str:
        return ", ".join(f"{x}{state}" for x in boxes.split(", "))

    dot = f"{w}QRadioButton::indicator"
    return f"""{button_qss(scheme, f"{w}QPushButton, {w}QComboBox", k)}
{w}QComboBox::drop-down {{ border: none; width: {round(20 * k)}px; }}
{w}QComboBox::down-arrow {{ image: url({sign("down", scheme)}); width: {arrow}px;
  height: {arrow}px; }}
{w}QComboBox QAbstractItemView {{ background: {c["surface-raised"]}; color: {c["text"]};
  border: {thin}px solid {c["border-strong"]}; selection-background-color: {c["accent-soft"]};
  selection-color: {c["accent-text"]}; }}
{w}QCheckBox, {w}QRadioButton {{ background: transparent; color: {c["text"]}; }}
{w}QCheckBox:disabled, {w}QRadioButton:disabled {{ color: {c["faded"]}; }}
{boxes}, {dot} {{ width: {box}px; height: {box}px; background: {c["input"]};
  border: {thin}px solid {c["control-edge"]}; border-radius: {radius("tiny", k)}px; }}
{dot} {{ border-radius: {box // 2 + thin}px; }}
{on(":hover")}, {dot}:hover {{ border-color: {c["accent"]}; }}
{w}QCheckBox:focus, {w}QRadioButton:focus {{ color: {c["accent-text"]}; }}
{on(":checked")} {{ background: {c["accent-soft"]}; border-color: {c["accent"]};
  image: url({sign("tick", scheme)}); }}
{on(":indeterminate")} {{ background: {c["accent-soft"]}; border-color: {c["accent"]}; }}
{dot}:checked {{ background: {c["accent-soft"]}; border-color: {c["accent"]};
  image: url({sign("dot", scheme)}); }}
{on(":disabled")}, {dot}:disabled {{ background: {c["surface-raised"]};
  border-color: {c["border"]}; }}
"""


def label_html(name: str, fact: str = "", scheme: str = "dark", base_px: int = 13) -> str:
    """A label, strong, and the quiet fact after it, soft: "**Graph** 4 nodes"."""
    c = COLOURS[scheme_of(scheme)]
    said = f'<span style="font-weight:700; color:{c["title"]}">{escape(name)}</span>'
    if fact:
        small = px(base_px, "small")
        said += (
            f'<span style="font-weight:400; font-size:{small}px; color:{c["text-dim"]}">'
            f"&nbsp;&nbsp;{escape(fact)}</span>"
        )
    return said


def chrome_qss(scheme: str = "dark", density: str = "comfortable", base_px: int = 13) -> str:
    """A panel's own chrome: frame, a plain title bar of the panel's own shade, section headers,
    grips, drop marks."""
    c = COLOURS[scheme_of(scheme)]
    s0 = space(0, density)
    r, rs = RADIUS, RADIUS_SMALL
    return f"""
QFrame#mpanel {{ background: {c["surface"]}; color: {c["text"]};
  border: 1px solid {c["border"]}; border-radius: {r}px; }}
QFrame#mpanel[placement="floating"], QFrame#mpanel[placement="shrunk"] {{
  border: 1px solid {c["border-strong"]}; }}
QFrame#mpanel[attention="high"] {{ border: 1px solid {c["accent"]}; }}
QWidget#mpanel-bar {{ background: transparent; border-top-left-radius: {r}px;
  border-top-right-radius: {r}px; border: none; }}
QLabel#mpanel-title {{ font-weight: bold; color: {c["title"]}; background: transparent;
  font-size: {px(base_px, "title")}px; }}
QFrame#mpanel[attention="low"] QLabel#mpanel-title {{ color: {c["text-dim"]};
  font-weight: normal; }}
QToolButton#mpanel-button {{ background: transparent; border: none; color: {c["text-dim"]};
  padding: 0 {s0}px; border-radius: {rs}px; }}
QToolButton#mpanel-button:hover {{ background: {c["hover"]}; color: {c["title"]}; }}
QToolButton#mpanel-button:pressed {{ background: {c["pressed"]}; }}
QToolButton#mpanel-button:focus {{ border: 1px solid {c["accent"]}; }}
QToolButton#mpanel-more {{ background: transparent; color: {c["text-dim"]};
  border: none; padding: 0 {s0}px; border-radius: {rs}px; }}
QToolButton#mpanel-more:hover {{ background: {c["hover"]}; color: {c["title"]}; }}
QFrame#mpanel-section {{ background: transparent; border: none; }}
QWidget#mpanel-header {{ background: {c["surface-raised"]}; border-radius: {rs}px; }}
QLabel#mpanel-section-title {{ color: {c["title"]}; font-weight: bold; background: transparent; }}
QLabel#mpanel-context {{ color: {c["text-dim"]}; background: transparent;
  font-size: {px(base_px, "small")}px; }}
{popup_qss(scheme, density, "QFrame#mpanel")}
QFrame#mpanel-drop {{ background: {c["accent-soft"]}; border: 2px solid {c["accent"]};
  border-radius: {rs}px; }}
QFrame#mpanel QLabel#mpanel-grip {{ color: {c["border-strong"]}; background: transparent; }}
"""


def content_qss(scheme: str = "dark", density: str = "comfortable", base_px: int = 13) -> str:
    """The widgets inside a panel (scoped to ``QFrame#mpanel``): hover, pressed and keyboard
    focus look the same everywhere."""
    c = COLOURS[scheme_of(scheme)]
    s0, s1, s2 = (space(k, density) for k in range(3))
    rs = RADIUS_SMALL
    p = "QFrame#mpanel"
    inputs = ", ".join(
        f"{p} {w}"
        for w in ("QLineEdit", "QPlainTextEdit", "QTextEdit", "QTextBrowser", "QTreeView",
                  "QListView", "QTableView", "QSpinBox", "QDoubleSpinBox")
    )  # fmt: skip
    focused = ", ".join(f"{w}:focus" for w in inputs.split(", "))
    return f"""
{p} QWidget {{ color: {c["text"]}; }}
{p} QFrame#mpanel-column, {p} QWidget#mpanel-inner {{ background: transparent; }}
{inputs} {{ background: {c["input"]}; color: {c["text"]}; border: 1px solid {c["border"]};
  border-radius: {rs}px; selection-background-color: {c["accent-soft"]};
  selection-color: {c["text"]}; }}
{focused} {{ border: 1px solid {c["accent"]}; }}
{controls_qss(scheme, p)}
{p} QToolButton {{ border-radius: {rs}px; }}
{p} QToolButton:hover {{ background: {c["hover"]}; }}
{p} QToolButton:checked {{ background: {c["accent-soft"]}; color: {c["accent-text"]}; }}
{p} QAbstractItemView::item:hover {{ background: {c["hover"]}; }}
{p} QAbstractItemView::item:selected {{ background: {c["accent-soft"]};
  color: {c["accent-text"]}; }}
{p} QHeaderView::section {{ background: {c["surface-raised"]}; color: {c["text-dim"]};
  border: none; border-bottom: 1px solid {c["border"]}; padding: {s0}px; }}
{p} QTabBar::tab {{ background: {c["surface-raised"]}; color: {c["text"]};
  padding: {s0}px {s1}px; border-top-left-radius: {rs}px; border-top-right-radius: {rs}px; }}
{p} QTabBar::tab:hover {{ background: {c["hover"]}; }}
{p} QTabBar::tab:selected {{ background: {c["accent-soft"]}; color: {c["accent-text"]}; }}
{p} QLabel {{ background: transparent; }}
{p} QScrollBar:vertical {{ background: transparent; width: {s2}px; margin: 0; }}
{p} QScrollBar::handle:vertical {{ background: {c["border-strong"]};
  border-radius: {max(2, s2 // 2)}px; min-height: 24px; }}
{p} QScrollBar:horizontal {{ background: transparent; height: {s2}px; margin: 0; }}
{p} QScrollBar::handle:horizontal {{ background: {c["border-strong"]};
  border-radius: {max(2, s2 // 2)}px; min-width: 24px; }}
{p} QScrollBar::add-line, {p} QScrollBar::sub-line {{ width: 0; height: 0; }}
"""


def popup_qss(scheme: str = "dark", density: str = "comfortable", within: str = "") -> str:
    """Menus, dialogs and message boxes opened from inside a panel or a card (``within``: its
    selector). A sheet reaches what is opened from its widgets too: without these a popup takes the
    panel's text colour on the application's ground, and may not be readable (2026-12-22)."""
    c = COLOURS[scheme_of(scheme)]
    w = f"{within} " if within else ""
    ground = f"background: {c['surface']}; color: {c['text']};"
    plain = ", ".join(f"{w}QDialog {x}" for x in ("QLabel", "QCheckBox", "QRadioButton"))
    return f"""{menu_qss(scheme, density, w)}
{w}QDialog, {w}QMessageBox {{ {ground} }}
{plain}, {w}QDialog QGroupBox {{ background: transparent; color: {c["text"]}; }}
"""


def menu_qss(scheme: str = "dark", density: str = "comfortable", w: str = "") -> str:
    c, thin = COLOURS[scheme_of(scheme)], BORDER["thin"]
    s0, s1, s3 = space(0, density), space(1, density), space(3, density)
    return f"""
{w}QMenu {{ background: {c["surface-raised"]}; color: {c["text"]};
  border: {thin}px solid {c["border-strong"]}; padding: {s0}px; }}
{w}QMenu::item {{ padding: {s0}px {s3}px; border-radius: {RADIUS_SMALL}px; color: {c["text"]};
  background: transparent; }}
{w}QMenu::item:selected {{ background: {c["accent-soft"]}; color: {c["accent-text"]}; }}
{w}QMenu::item:disabled {{ color: {c["faded"]}; }}
{w}QMenu::separator {{ height: {thin}px; background: {c["border"]}; margin: {s0}px {s1}px; }}
"""


def app_qss(scheme: str = "dark", density: str = "comfortable", base_px: int | None = None) -> str:
    """Menus, tooltips and the desk's own bars, in the desk's scheme; their text by ``base_px``
    (None: as large as the application's)."""
    c = COLOURS[scheme_of(scheme)]
    s0 = space(0, density)
    sizes = ""
    if base_px is not None:
        sizes = f"""
QMenuBar, QMenuBar > QWidget {{ font-size: {px(base_px, "bar")}px; }}
QMenu {{ font-size: {px(base_px, "body")}px; }}"""
    return f"""{menu_qss(scheme, density)}{sizes}
QToolTip {{ background: {c["surface-raised"]}; color: {c["text"]};
  border: 1px solid {c["border-strong"]}; padding: {s0}px; }}
QWidget#mpanel-desk {{ background: {c["window"]}; }}
QWidget#mpanel-deskbar {{ background: {c["surface"]}; border-top: 1px solid {c["border"]}; }}
"""
