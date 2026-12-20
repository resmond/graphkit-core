"""Design values for panels, without Qt (qt-graphkit D69): one table every look is drawn from.

In the spirit of ``perspective.palette`` (named colours, each with the roles it plays): colours are
named by **role** (surface, border, text, accent, the signal roles mark, info, ok, error ...,
the agent's own: ``agent`` when it talks and points, ``hearing`` an open microphone, ``working``
while it thinks; and ``selected``, the graph's selection yellow) for three **schemes** (dark,
medium: a slate between the two, light), beside corner radii by kind (``RADII``, ``radius``),
border widths, a spacing scale, shadow depths (elevation), a type scale, motion, two densities
and a family accent per kind of panel (taken from the palette's swatches, so a palette file
recolours them too). The style sheet generators turn them into Qt style sheet text (plain
strings: a host only applies them):

- ``chrome_qss``: a panel's frame, title bar, section headers, grips and drop marks;
- ``content_qss``: the widgets inside a panel, with the same hover, pressed and keyboard focus
  looks everywhere (scoped to panels, so a host's own widgets elsewhere are left alone);
- ``app_qss``: menus, tooltips and the window's bars.

**Tones**: attention named by scheme. ``TONES`` is one reference mapping (the owner's, for the
review of 2026-12-18): low recedes into the dark, medium (in the talk) sits in the slate, high
(the focus) comes forward in the light. A theme may draw the three levels with any colours and
contrast; panels only know low, medium and high.
"""

from __future__ import annotations

from dataclasses import dataclass

from graphkit_core.perspective.palette import palette

SCHEMES = ("dark", "medium", "light")

COLOURS: dict[str, dict[str, str]] = {
    "dark": {
        "window": "#1b1e23", "surface": "#22262d", "surface-raised": "#2b3038",
        "input": "#262a31", "border": "#3b4252", "border-strong": "#4c566a",
        "text": "#d8dee9", "text-dim": "#8b93a1", "title": "#eceff4", "accent": "#88c0d0",
        "accent-soft": "#2b3f55", "accent-text": "#9fc6ee", "warn": "#ebcb8b",
        "danger": "#e5484d", "hover": "#323844", "pressed": "#3b4252", "subject": "#88c0d0",
        "related": "#2f4a5c", "faded": "#5a616d", "canvas": "#181a1f",
        "mark": "#e0a43a", "on-mark": "#111111", "info": "#5b8bbd", "ok": "#7fc28a",
        "error": "#ff8a7a", "agent": "#ff9f1c", "hearing": "#e5484d", "working": "#4c9be8",
        "selected": "#fecf2a",
    },
    "medium": {
        "window": "#3a4049", "surface": "#4a515c", "surface-raised": "#565e6a",
        "input": "#424852", "border": "#6b7482", "border-strong": "#808998",
        "text": "#eef1f5", "text-dim": "#bfc6d0", "title": "#ffffff", "accent": "#a8d8ea",
        "accent-soft": "#3e5b70", "accent-text": "#c2e6f7", "warn": "#f5d78e",
        "danger": "#ff7b7b", "hover": "#5f6774", "pressed": "#6b7482", "subject": "#a8d8ea",
        "related": "#47616f", "faded": "#8c94a0", "canvas": "#434952",
        "mark": "#f0b85a", "on-mark": "#111111", "info": "#8fb4dc", "ok": "#9ad4a4",
        "error": "#ffa595", "agent": "#ffb347", "hearing": "#ff7b7b", "working": "#7db6ef",
        "selected": "#fecf2a",
    },
    "light": {
        "window": "#e9ecf0", "surface": "#f7f8fa", "surface-raised": "#ffffff",
        "input": "#ffffff", "border": "#cdd3db", "border-strong": "#aab3bf",
        "text": "#1f2328", "text-dim": "#5d6673", "title": "#0f1216", "accent": "#2f6fae",
        "accent-soft": "#dbe8f6", "accent-text": "#1d5a96", "warn": "#8a5a00",
        "danger": "#c4302b", "hover": "#eef1f5", "pressed": "#dde3ea", "subject": "#2f6fae",
        "related": "#dce9f5", "faded": "#a3aab4", "canvas": "#eef1f4",
        "mark": "#a86d00", "on-mark": "#ffffff", "info": "#2f6fae", "ok": "#2e7d43",
        "error": "#c4302b", "agent": "#c25e00", "hearing": "#c4302b", "working": "#1f6fc0",
        "selected": "#c99a00",
    },
}  # fmt: skip

# corner radii by kind; "pill" is more than half of any height (Qt draws it as a half circle)
RADII = {"tiny": 3, "small": 4, "medium": 6, "large": 8, "xlarge": 10, "pill": 999}
RADIUS, RADIUS_SMALL = RADII["medium"], RADII["small"]
BORDER = {"thin": 1, "thick": 2}  # line widths
SPACE = (4, 8, 12, 16)
ELEVATION = {0: (0, 0, 0), 1: (18, 4, 90), 2: (30, 8, 140)}  # level: (blur, y offset, alpha)
TYPE = {"title": 1.15, "body": 1.0, "small": 0.85, "mono": 0.95}
MOTION_MS = {"on": 220, "reduced": 0}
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


@dataclass(frozen=True)
class Attention:
    opacity: float
    title: str  # a colour role
    border: str  # a colour role
    elevation: int


ATTENTION_LOOK = {
    "low": Attention(0.45, "text-dim", "border", 0),
    "medium": Attention(1.0, "title", "border", 1),
    "high": Attention(1.0, "accent", "accent", 2),
}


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


BAR_TINT = 0.22  # how much of the panel's family accent (else the scheme's accent) its bar takes


def mix(a: str, b: str, t: float) -> str:
    """``a`` with ``t`` of ``b`` mixed in (#rrggbb)."""
    pa = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb, strict=True))


def bar_colour(scheme: str, family_accent: str = "") -> str:
    """A panel bar's colour: the raised surface tinted with its family's accent, or with the
    scheme's accent for a panel of no family - never plain grey (owner, 2026-12-19)."""
    c = COLOURS[scheme_of(scheme)]
    return mix(c["surface-raised"], family_accent or c["accent"], BAR_TINT)


def chrome_qss(
    scheme: str = "dark", density: str = "comfortable", base_px: int = 13, bar: str = ""
) -> str:
    """A panel's own chrome: frame, title bar (tinted, a line across its bottom), section
    headers, grips, drop marks. ``bar``: the bar's colour (default ``bar_colour(scheme)``)."""
    c = COLOURS[scheme_of(scheme)]
    bar = bar or bar_colour(scheme)
    s0 = space(0, density)
    r, rs = RADIUS, RADIUS_SMALL
    return f"""
QFrame#mpanel {{ background: {c["surface"]}; color: {c["text"]};
  border: 1px solid {c["border"]}; border-radius: {r}px; }}
QFrame#mpanel[placement="floating"], QFrame#mpanel[placement="shrunk"] {{
  border: 1px solid {c["border-strong"]}; }}
QFrame#mpanel[attention="high"] {{ border: 2px solid {c["accent"]}; }}
QWidget#mpanel-bar {{ background: {bar}; border-top-left-radius: {r}px;
  border-top-right-radius: {r}px; border-bottom: 1px solid {c["border-strong"]}; }}
QLabel#mpanel-title {{ font-weight: bold; color: {c["title"]}; background: transparent;
  font-size: {px(base_px, "title")}px; }}
QFrame#mpanel[attention="low"] QLabel#mpanel-title {{ color: {c["text-dim"]};
  font-weight: normal; }}
QFrame#mpanel[attention="high"] QLabel#mpanel-title {{ color: {c["accent"]}; }}
QToolButton#mpanel-button {{ background: transparent; border: none; color: {c["accent-text"]};
  padding: 0 {s0}px; border-radius: {rs}px; }}
QToolButton#mpanel-button:hover {{ background: {c["hover"]}; }}
QToolButton#mpanel-button:pressed {{ background: {c["pressed"]}; }}
QToolButton#mpanel-button:focus {{ border: 1px solid {c["accent"]}; }}
QToolButton#mpanel-more {{ background: transparent; color: {c["accent-text"]};
  border: 1px solid {c["border-strong"]}; padding: 0 {s0}px; border-radius: {rs}px; }}
QToolButton#mpanel-more:hover {{ background: {c["hover"]}; }}
QFrame#mpanel-section {{ background: transparent; border: none; }}
QWidget#mpanel-header {{ background: {c["surface-raised"]}; border-radius: {rs}px; }}
QLabel#mpanel-section-title {{ color: {c["text"]}; font-weight: bold; background: transparent; }}
QLabel#mpanel-context {{ color: {c["text-dim"]}; background: transparent;
  font-size: {px(base_px, "small")}px; }}
QFrame#mpanel-drop {{ background: {c["accent-soft"]}; border: 2px solid {c["accent"]};
  border-radius: {rs}px; }}
QLabel#mpanel-grip {{ color: {c["border-strong"]}; background: transparent; }}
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
                  "QListView", "QTableView", "QSpinBox", "QComboBox")
    )  # fmt: skip
    focused = ", ".join(f"{w}:focus" for w in inputs.split(", "))
    return f"""
{p} QWidget {{ color: {c["text"]}; }}
{p} QFrame#mpanel-column, {p} QWidget#mpanel-inner {{ background: transparent; }}
{inputs} {{ background: {c["input"]}; color: {c["text"]}; border: 1px solid {c["border"]};
  border-radius: {rs}px; selection-background-color: {c["accent-soft"]};
  selection-color: {c["text"]}; }}
{focused} {{ border: 1px solid {c["accent"]}; }}
{p} QPushButton {{ background: {c["surface-raised"]}; color: {c["text"]};
  border: 1px solid {c["border-strong"]}; border-radius: {rs}px; padding: {s0}px {s1}px; }}
{p} QPushButton:hover {{ background: {c["hover"]}; }}
{p} QPushButton:pressed {{ background: {c["pressed"]}; }}
{p} QPushButton:focus {{ border: 1px solid {c["accent"]}; }}
{p} QPushButton:checked {{ background: {c["accent-soft"]}; color: {c["accent-text"]};
  border-color: {c["accent"]}; }}
{p} QPushButton:disabled {{ color: {c["faded"]}; }}
{p} QToolButton {{ border-radius: {rs}px; }}
{p} QToolButton:hover {{ background: {c["hover"]}; }}
{p} QAbstractItemView::item:hover {{ background: {c["hover"]}; }}
{p} QAbstractItemView::item:selected {{ background: {c["accent-soft"]}; color: {c["text"]}; }}
{p} QHeaderView::section {{ background: {c["surface-raised"]}; color: {c["text-dim"]};
  border: none; border-bottom: 1px solid {c["border"]}; padding: {s0}px; }}
{p} QTabBar::tab {{ background: {c["surface-raised"]}; color: {c["text"]};
  padding: {s0}px {s1}px; border-top-left-radius: {rs}px; border-top-right-radius: {rs}px; }}
{p} QTabBar::tab:hover {{ background: {c["hover"]}; }}
{p} QTabBar::tab:selected {{ background: {c["accent-soft"]}; color: {c["accent-text"]}; }}
{p} QLabel {{ background: transparent; }}
{p} QCheckBox, {p} QRadioButton {{ background: transparent; }}
{p} QScrollBar:vertical {{ background: transparent; width: {s2}px; margin: 0; }}
{p} QScrollBar::handle:vertical {{ background: {c["border-strong"]};
  border-radius: {max(2, s2 // 2)}px; min-height: 24px; }}
{p} QScrollBar:horizontal {{ background: transparent; height: {s2}px; margin: 0; }}
{p} QScrollBar::handle:horizontal {{ background: {c["border-strong"]};
  border-radius: {max(2, s2 // 2)}px; min-width: 24px; }}
{p} QScrollBar::add-line, {p} QScrollBar::sub-line {{ width: 0; height: 0; }}
"""


def app_qss(scheme: str = "dark", density: str = "comfortable", base_px: int = 13) -> str:
    """Menus, tooltips and the desk's own bars, in the desk's scheme."""
    c = COLOURS[scheme_of(scheme)]
    s0, s1, s3 = space(0, density), space(1, density), space(3, density)
    rs = RADIUS_SMALL
    return f"""
QMenu {{ background: {c["surface-raised"]}; color: {c["text"]}; border: 1px solid {c["border"]};
  padding: {s0}px; }}
QMenu::item {{ padding: {s0}px {s3}px; border-radius: {rs}px; }}
QMenu::item:selected {{ background: {c["accent-soft"]}; }}
QMenu::item:disabled {{ color: {c["text-dim"]}; }}
QToolTip {{ background: {c["surface-raised"]}; color: {c["text"]};
  border: 1px solid {c["border"]}; }}
QWidget#mpanel-desk {{ background: {c["window"]}; }}
QWidget#mpanel-deskbar {{ background: {c["surface"]}; border-top: 1px solid {c["border"]}; }}
QWidget#mpanel-deskbar QPushButton {{ padding: {s0}px {s1}px; }}
"""
