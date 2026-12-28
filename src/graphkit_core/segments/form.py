"""The form every layout segment answers in. Plain data; y grows downward, as in a scene.

Sides are ``above``, ``below``, ``left``, ``right`` and ``around``. How free a join is, is said in
the words of the Eclipse Layout Kernel's port constraints: ``free``, ``fixed side``, ``fixed order``
and ``fixed position``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from graphkit_core.model.framing import Rect

Point = tuple[float, float]


@dataclass(frozen=True)
class Join:
    """Where something else may attach: ``at`` is an item, or "" for the whole shape."""

    at: str
    side: str
    freedom: str = "free"


@dataclass(frozen=True)
class Course:
    """One link's way from item to item: the sides it leaves and enters by, and the points it passes
    where the shape found room for it. Whether it bends or curves at them is the drawer's."""

    source: str
    leaves: str
    target: str
    enters: str
    via: tuple[Point, ...] = ()


@dataclass(frozen=True)
class Shape:
    """A shape laid out from (0, 0). ``size`` is the room it takes, points of courses included.
    ``head`` is the item that stands for it when something larger places it, or "" for the whole."""

    items: Mapping[str, Rect]
    size: tuple[float, float]
    head: str = ""
    joins: tuple[Join, ...] = ()
    courses: tuple[Course, ...] = ()
