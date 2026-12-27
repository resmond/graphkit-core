"""Who gets how much of the window, and when (no Qt; qt-graphkit D43, its ``docs/space.md``).

A panel can show itself in a few **forms**, from full to a strip. Each form is a **bid**: the least
size that works, the size it would like, and how useful it is. A change of focus, of the window's
size, or a panel opened or closed starts one round:

1. **Interest** follows from the focus and the plan's ties (``interest``).
2. **Bids go up** the tree of rows and columns (``_need``).
3. **The choice** is made at the top (``decide``): the best set of forms that fits.
4. **Grants come down** once (``_share``): what is left over goes to the most interesting first. No
   panel answers a grant with another bid.

Two lessons of the first trial are built in:

- **The focus comes first.** Its form is chosen before the others', whatever they are worth
  together; and if it cannot have its best form, the choice that comes nearest to that size wins.
- **Small forms need their own place.** A form marked ``shelf`` stands on a strip along the left
  edge, with the others like it, and takes no row or column of its own.

A change costs something, so that of two nearly equal answers the one nearer to now wins. A **pin**
keeps a panel's form, and its size if it has one. A panel that the person put somewhere by hand is
left out of the plan; the rest share ``largest_beside`` it.

Everything about one window (the tree, the ties, the forms) is data, so each host brings its own.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

GAP = 8  # px between panels
FOCUS, TIED, REST = 1.0, 0.45, 0.15  # interest
CHANGE = 0.04  # what another form costs, in usefulness times interest
AFTER_KEY = 1.5  # s without a key before anything moves in a window that is typed in
ROW, COLUMN = "row", "column"

Size = tuple[int, int]


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def size(self) -> Size:
        return self.width, self.height


@dataclass(frozen=True)
class Form:
    """One way a panel can show itself. ``worth``: from 0 (nothing to see) to 1 (all it can do).
    ``shelf``: it stands on the strip along the edge."""

    name: str
    least: Size
    wish: Size
    worth: float
    shelf: bool = False

    @property
    def hidden(self) -> bool:
        return self.least == (0, 0)


HIDDEN = Form("hidden", (0, 0), (0, 0), 0.0)


@dataclass(frozen=True)
class Split:
    """Parts side by side (a ``row``) or one above the other (a ``column``): names or splits."""

    kind: str
    parts: tuple[str | Split, ...]


@dataclass(frozen=True)
class Plan:
    """One window: its panels' forms, where they stand, and what belongs together."""

    panels: Mapping[str, Sequence[Form]]
    tree: str | Split
    ties: Mapping[str, Sequence[str]] = field(default_factory=dict)

    def names(self) -> list[str]:
        return _names(self.tree)


@dataclass(frozen=True)
class Pin:
    """What the person fixed: the form, and its size if they gave it one."""

    form: str
    size: Size | None = None


@dataclass(frozen=True)
class Arrangement:
    forms: dict[str, str]
    places: dict[str, Rect]  # of every panel that is not hidden


def _names(part: str | Split) -> list[str]:
    if isinstance(part, str):
        return [part]
    return [n for p in part.parts for n in _names(p)]


def interest(plan: Plan, focus: str) -> dict[str, float]:
    tied = set(plan.ties.get(focus, ()))
    return {n: FOCUS if n == focus else TIED if n in tied else REST for n in plan.names()}


def _need(part: str | Split, forms: Mapping[str, Form], wish: bool = False) -> Size:
    """The bids of everything in ``part`` as one bid; (0, 0): nothing stands here."""
    if isinstance(part, str):
        form = forms[part]
        return (0, 0) if form.shelf else form.wish if wish else form.least
    sizes = [s for p in part.parts if (s := _need(p, forms, wish)) != (0, 0)]
    if not sizes:
        return 0, 0
    gaps = GAP * (len(sizes) - 1)
    wide, high = [s[0] for s in sizes], [s[1] for s in sizes]
    return (sum(wide) + gaps, max(high)) if part.kind == ROW else (max(wide), sum(high) + gaps)


def _shelf(names: Sequence[str], forms: Mapping[str, Form]) -> tuple[list[str], int, int]:
    """Who stands on the shelf, its width and its height."""
    on = [n for n in names if forms[n].shelf]
    if not on:
        return [], 0, 0
    high = sum(forms[n].least[1] for n in on) + GAP * (len(on) - 1)
    return on, max(forms[n].least[0] for n in on), high


def _share(
    part: str | Split,
    forms: Mapping[str, Form],
    room: Rect,
    care: Mapping[str, float],
    out: dict[str, Rect],
) -> None:
    if isinstance(part, str):
        out[part] = room
        return
    parts = [p for p in part.parts if _need(p, forms) != (0, 0)]
    if not parts:
        return
    along = 0 if part.kind == ROW else 1
    sizes = [_need(p, forms)[along] for p in parts]
    wishes = [_need(p, forms, True)[along] for p in parts]
    left = room.size[along] - sum(sizes) - GAP * (len(parts) - 1)
    cares = [max(care[n] for n in _names(p)) for p in parts]
    order = sorted(range(len(parts)), key=lambda i: -cares[i])
    for i in order:
        more = max(0, min(left, wishes[i] - sizes[i]))
        sizes[i] += more
        left -= more
    sizes[order[0]] += max(left, 0)  # more than anyone wished: the most interesting one's
    at = room.x if along == 0 else room.y
    for p, size in zip(parts, sizes, strict=True):
        if along == 0:
            place = Rect(at, room.y, size, room.height)
        else:
            place = Rect(room.x, at, room.width, size)
        _share(p, forms, place, care, out)
        at += size + GAP


def _arrange(
    plan: Plan, forms: Mapping[str, Form], size: Size, care: Mapping[str, float]
) -> dict[str, Rect]:
    out: dict[str, Rect] = {}
    on, wide, _ = _shelf(plan.names(), forms)
    y = 0
    for name in on:
        high = forms[name].least[1]
        out[name] = Rect(0, y, wide, high)
        y += high + GAP
    beside = wide + GAP if on else 0
    _share(plan.tree, forms, Rect(beside, 0, size[0] - beside, size[1]), care, out)
    return out


def _fits(plan: Plan, forms: Mapping[str, Form], size: Size) -> bool:
    on, wide, high = _shelf(plan.names(), forms)
    need = _need(plan.tree, forms)
    across = need[0] + (wide + (GAP if need[0] else 0) if on else 0)
    return across <= size[0] and max(need[1], high) <= size[1]


def decide(
    plan: Plan,
    size: Size,
    focus: str,
    now: Mapping[str, str] | None = None,
    pins: Mapping[str, Pin] | None = None,
) -> Arrangement | None:
    """The forms and places for ``focus`` in a room of ``size``. ``now``: the forms there are.
    None: not even the smallest forms fit, so the host leaves everything as it is."""
    names, care, pins = plan.names(), interest(plan, focus), pins or {}
    bids: list[list[Form]] = []
    for name in names:
        forms = list(plan.panels[name])
        if (pin := pins.get(name)) is not None:
            forms = [f for f in forms if f.name == pin.form] or forms
            if pin.size is not None:
                forms = [Form(f.name, pin.size, pin.size, f.worth, f.shelf) for f in forms]
        bids.append(forms)
    if focus not in names:
        return None
    sets = [
        forms
        for combo in itertools.product(*bids)
        if _fits(plan, forms := dict(zip(names, combo, strict=True)), size)
    ]
    if not sets:
        return None
    most = max(forms[focus].worth for forms in sets)  # the focus first
    sets = [forms for forms in sets if forms[focus].worth == most]
    best = max(plan.panels[focus], key=lambda f: f.worth)

    def near(forms: Mapping[str, Form]) -> float:
        """How near the focus comes to the least size of its best form (1: it has that)."""
        if most >= best.worth or forms[focus].hidden:
            return 1.0
        got = _arrange(plan, forms, size, care)[focus]
        return min(got.width / best.least[0], 1.0) * min(got.height / best.least[1], 1.0)

    def value(forms: Mapping[str, Form]) -> tuple[float, float]:
        good = sum(care[n] * f.worth for n, f in forms.items())
        if now:
            good -= CHANGE * sum(f.name != now.get(n, f.name) for n, f in forms.items())
        return round(near(forms), 2), good

    chosen = max(sets, key=value)
    places = _arrange(plan, chosen, size, care)
    return Arrangement({n: f.name for n, f in chosen.items()}, places)


def largest_beside(room: Rect, taken: Rect) -> Rect:
    """The largest part of ``room`` on one side of ``taken``, which a person placed by hand."""
    right, bottom = room.x + room.width, room.y + room.height
    left_of, below_from = taken.x - GAP, taken.y + taken.height + GAP
    right_from, above = taken.x + taken.width + GAP, taken.y - GAP
    sides = [
        Rect(room.x, room.y, left_of - room.x, room.height),
        Rect(right_from, room.y, right - right_from, room.height),
        Rect(room.x, room.y, room.width, above - room.y),
        Rect(room.x, below_from, room.width, bottom - below_from),
    ]
    return max(sides, key=lambda r: max(r.width, 0) * max(r.height, 0))


def _meets(a: Rect, b: Rect) -> bool:
    return (
        a.x < b.x + b.width
        and b.x < a.x + a.width
        and a.y < b.y + b.height
        and b.y < a.y + a.height
    )


def clear_place(
    room: Rect,
    home: Rect,
    keep: Sequence[Rect],
    rather: Sequence[Rect] = (),
    others: Sequence[Rect] = (),
) -> Rect:
    """Where a small panel that stands at ``home`` goes in ``room`` so that it covers none of
    ``keep`` and, if it can, nothing of ``rather``. It stays at home while it covers neither;
    when it has to go, it goes to the nearest such place, off ``others`` too if there is one.
    Without room anywhere it stays at home (D44)."""

    def free(at: Rect, taken: Sequence[Rect]) -> bool:
        return not any(_meets(at, r) for r in taken)

    if free(home, [*keep, *rather]):
        return home
    xs, ys = {home.x, room.x, room.x + room.width - home.width}, {home.y, room.y}
    ys.add(room.y + room.height - home.height)
    for r in (*keep, *rather, *others):  # free room touches the edge of something
        xs |= {r.x - GAP - home.width, r.x + r.width + GAP}
        ys |= {r.y - GAP - home.height, r.y + r.height + GAP}
    xs = {x for x in xs if room.x <= x <= room.x + room.width - home.width}
    ys = {y for y in ys if room.y <= y <= room.y + room.height - home.height}
    places = [Rect(x, y, home.width, home.height) for x in xs for y in ys]
    places.sort(key=lambda p: (abs(p.x - home.x) + abs(p.y - home.y), p.x, p.y))
    for taken in ([*keep, *rather, *others], [*keep, *rather], [*keep, *others], keep):
        for place in places:
            if free(place, taken):
                return place
    return home


def review_plan(
    strips: Mapping[str, Size], code: Mapping[str, Size], lenses: Size, graph: bool = True
) -> Plan:
    """The plan of a graph with the Lenses panel and the code window over it, from left to right.

    ``strips``: the open panels of these two, with the size of each one's strip. ``code``: the sizes
    that show 60 characters by 12 lines (``part``), 100 by 25 (``full``) and as much as is of use
    (``wish``). ``lenses``: the least size in which the Lenses panel works. Without the ``graph``
    (it is off stage, D47) the two share the whole window, and what is left over is the code's."""
    panels: dict[str, Sequence[Form]] = {}
    if "lenses" in strips:
        size = strips["lenses"]
        wish = max(lenses[0], 760), max(lenses[1], 1000)
        strip = Form("strip", size, size, 0.15, True)
        panels["lenses"] = Form("full", lenses, wish, 1), strip
    if "code" in strips:
        size = strips["code"]
        panels["code"] = (
            Form("full", code["full"], code["wish"], 1),
            Form("part", code["part"], code["full"], 0.6),
            Form("strip", size, size, 0.15, True),
        )
    if not graph:
        if "lenses" in strips:  # one width, whichever of the two has the focus
            wide = Form("wide", (wish[0], lenses[1]), wish, 1)
            panels["lenses"] = wide, Form("full", lenses, wish, 0.95), strip
        if "code" in strips:  # all that is free
            panels["code"] = tuple(
                f if f.shelf else Form(f.name, f.least, (9999, 9999), f.worth)
                for f in panels["code"]
            )
        panels["graph"] = (Form("ground", (1, 1), (1 if "code" in strips else 9999, 1), 0),)
        ties = {"code": ("lenses",), "lenses": ("code",), "graph": ("lenses", "code")}
        return Plan(panels, Split(ROW, tuple(panels)), ties)
    panels["graph"] = (
        Form("full", (800, 480), (9999, 9999), 1),
        Form("map", (320, 240), (600, 9999), 0.5),
        HIDDEN,  # behind the others; a click beside them, or their closing, brings it back
    )
    ties = {"code": ("lenses",), "lenses": ("code", "graph"), "graph": ("lenses",)}
    return Plan(panels, Split(ROW, tuple(panels)), ties)


class Attention:
    """What has the focus, from what the person (or the agent's pointer) did. A mouse that only
    passes over something is never an act."""

    def __init__(self) -> None:
        self.focus = ""  # empty: the person's own arrangement stands
        self._acts = 0
        self._pressed = ("", 0)  # where the mouse went down, and the acts until then

    def pressed(self, name: str) -> None:
        """The mouse went down in a panel ("": in none)."""
        self._pressed = (name, self._acts)

    def clicked(self) -> str:
        """The click is over, and has done its own work: the panel it was an act for. "" when it
        led to another act meanwhile, such as opening a panel: that one counts."""
        (name, acts), self._pressed = self._pressed, ("", 0)
        return name if acts == self._acts else ""

    def act(self, name: str) -> bool:
        """A click in a panel, a panel opened, the pointer arriving; whether the focus moved."""
        self._acts += 1
        moved, self.focus = name != self.focus, name
        return moved

    def closed(self, name: str) -> bool:
        """Whether the focus ended, so that the earlier arrangement returns."""
        if name != self.focus:
            return False
        self.focus = ""
        return True


def may_move(pressed: bool, typing: bool, since_key: float) -> bool:
    """Nothing moves under a pressed mouse, nor a moment after a key in a box for typing."""
    return not pressed and not (typing and since_key < AFTER_KEY)
