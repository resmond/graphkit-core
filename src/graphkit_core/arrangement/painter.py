"""The painter contract: what a stack's painter may be asked, and nothing more (no Qt; qt-graphkit
D70, from the layers-in-space draft and its FreeCAD boundaries, S3).

Only the painter knows how things are drawn. Layers, links, places and camera values stay plain
Python; a painter takes a plain picture per plane and rows of lines, and draws them from a
``StackCamera``. Picking ("which point of which plane is under the mouse") is answered by the
camera here, the same for every painter. Today's painter is OpenGL (qt-graphkit ``planes``);
inside FreeCAD it would be Coin, implementing the same methods.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from graphkit_core.arrangement.camera import StackCamera


@dataclass(frozen=True)
class PlaneLine:
    """A line from a point of one plane to a point of another (or the same). A depth may lie
    between two planes (an arch over a plane). ``rgba`` 0 to 1; ``width`` in pixels."""

    depth_a: float
    xa: float
    ya: float
    depth_b: float
    xb: float
    yb: float
    rgba: tuple[float, float, float, float] = (0.8, 0.8, 0.8, 0.5)
    width: float = 1.4

    def row(self) -> tuple[float, ...]:
        """The 11 numbers a painter takes."""
        return (
            self.depth_a,
            self.xa,
            self.ya,
            self.depth_b,
            self.xb,
            self.yb,
            *self.rgba,
            self.width,
        )


class Painter(Protocol):
    """A stack's painter. ``image`` is the host's picture type (a ``QImage`` under Qt)."""

    def put_picture(self, depth: int, image: Any) -> None:
        """A plane's picture: the layer's live view, drawn."""

    def put_lines(self, lines: Sequence[PlaneLine]) -> None:
        """Every line to draw, replacing the ones before."""

    def show_plane(self, depth: int, shown: bool) -> None:
        """A plane, and the lines that touch it, shown or not."""

    def look_from(self, camera: StackCamera, ms: int = 0) -> None:
        """Glide to the camera (0 ms: at once)."""

    @property
    def camera(self) -> StackCamera:
        """Where the camera stands now."""
        ...
