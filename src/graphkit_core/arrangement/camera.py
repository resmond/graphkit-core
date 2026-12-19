"""Where a stack's camera stands, and which point of which plane lies under the mouse (no Qt, no
drawing library; qt-graphkit D70).

The planes lie one above the other, ``gap`` apart, each holding a layer's picture (``rect``: the
plane in the layer's own units, y down). The camera looks at the plane ``target`` (a depth, may
lie between two), from ``near`` away, turned by ``yaw`` and ``pitch`` and moved by ``pan``. The
matrix is the painter's to use; picking (``under``, ``hits``) is answered here, so a painter of
any kind (OpenGL today, Coin inside FreeCAD later) gives the same answers, and tests need no
window. Field of view 35 degrees; y down everywhere outside the matrix.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

FOV = 35.0
CLIP_NEAR, CLIP_FAR = 20.0, 40000.0
NEAR_RANGE = (250.0, 20000.0)
PITCH_LIMIT = 89.0

Matrix = tuple[tuple[float, float, float, float], ...]
Rect = tuple[float, float, float, float]  # left, top, width, height


def _mul(a: Matrix, b: Matrix) -> Matrix:
    return tuple(
        tuple(sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)) for r in range(4)
    )


def _apply(m: Matrix, v: Sequence[float]) -> tuple[float, float, float, float]:
    x, y, z, w = (*v, 1.0) if len(v) == 3 else v
    return tuple(m[r][0] * x + m[r][1] * y + m[r][2] * z + m[r][3] * w for r in range(4))  # type: ignore[return-value]


def _translate(x: float, y: float, z: float) -> Matrix:
    return ((1, 0, 0, x), (0, 1, 0, y), (0, 0, 1, z), (0, 0, 0, 1))


def _rotate_x(deg: float) -> Matrix:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((1, 0, 0, 0), (0, c, -s, 0), (0, s, c, 0), (0, 0, 0, 1))


def _rotate_y(deg: float) -> Matrix:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((c, 0, s, 0), (0, 1, 0, 0), (-s, 0, c, 0), (0, 0, 0, 1))


def _perspective(aspect: float) -> Matrix:
    f = 1 / math.tan(math.radians(FOV) / 2)
    n, far = CLIP_NEAR, CLIP_FAR
    return (
        (f / aspect, 0, 0, 0),
        (0, f, 0, 0),
        (0, 0, (far + n) / (n - far), 2 * far * n / (n - far)),
        (0, 0, -1, 0),
    )


def invert(m: Matrix) -> Matrix | None:
    """The inverse of a 4 x 4 matrix (None: it has none)."""
    a = [list(row) + [1.0 if r == c else 0.0 for c in range(4)] for r, row in enumerate(m)]
    for c in range(4):
        pivot = max(range(c, 4), key=lambda r: abs(a[r][c]))
        if abs(a[pivot][c]) < 1e-12:
            return None
        a[c], a[pivot] = a[pivot], a[c]
        p = a[c][c]
        a[c] = [v / p for v in a[c]]
        for r in range(4):
            if r != c and a[r][c]:
                f = a[r][c]
                a[r] = [v - f * w for v, w in zip(a[r], a[c], strict=True)]
    return tuple(tuple(row[4:]) for row in a)  # type: ignore[return-value]


@dataclass(frozen=True)
class StackCamera:
    """The camera's values; ``replace`` (dataclasses) makes a changed one."""

    yaw: float = -32.0
    pitch: float = 20.0
    near: float = 4100.0
    gap: float = 520.0
    target: float = 0.0
    pan_x: float = 0.0
    pan_y: float = 0.0

    def values(self) -> tuple[float, ...]:
        return (self.yaw, self.pitch, self.near, self.gap, self.target, self.pan_x, self.pan_y)

    def towards(self, other: StackCamera, t: float) -> StackCamera:
        """The camera ``t`` (0 to 1) of the way to ``other``: a glide."""
        mixed = [a + (b - a) * t for a, b in zip(self.values(), other.values(), strict=True)]
        return StackCamera(*mixed)

    def turned(self, d_yaw: float, d_pitch: float) -> StackCamera:
        pitch = max(-PITCH_LIMIT, min(PITCH_LIMIT, self.pitch + d_pitch))
        return replace(self, yaw=self.yaw + d_yaw, pitch=pitch)

    def nearer(self, factor: float) -> StackCamera:
        low, high = NEAR_RANGE
        return replace(self, near=max(low, min(high, self.near * factor)))

    # ---- the matrix ------------------------------------------------------------------------
    def matrix(self, width: float, height: float) -> Matrix:
        """World to clip space, row-major: perspective, pan and distance, pitch, yaw, target."""
        m = _perspective(width / max(1.0, height))
        m = _mul(m, _translate(self.pan_x, self.pan_y, -self.near))
        m = _mul(m, _rotate_x(self.pitch))
        m = _mul(m, _rotate_y(self.yaw))
        return _mul(m, _translate(0, 0, -self.target * self.gap))

    def world(self, depth: float, x: float, y: float, rect: Rect) -> tuple[float, float, float]:
        """A point of a plane in the world: centred on the plane, y up, depth times the gap."""
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        return x - cx, cy - y, depth * self.gap

    def face(self, rect: Rect, width: float, height: float) -> float:
        """How far away a plane just fills the view."""
        half = math.tan(math.radians(FOV / 2))
        return 1.06 * max(rect[3] / 2 / half, rect[2] / 2 / half * height / max(1.0, width))

    # ---- the screen and the planes ---------------------------------------------------------
    def seen(
        self, depth: float, x: float, y: float, rect: Rect, width: float, height: float
    ) -> tuple[float, float] | None:
        """Where a point of a plane is on the screen, in pixels (None: behind the eye)."""
        v = _apply(self.matrix(width, height), self.world(depth, x, y, rect))
        if v[3] <= CLIP_NEAR:
            return None
        return (v[0] / v[3] + 1) / 2 * width, (1 - v[1] / v[3]) / 2 * height

    def under(
        self, px: float, py: float, depth: float, rect: Rect, width: float, height: float
    ) -> tuple[float, float] | None:
        """The point of a plane under a place on the screen, also outside the plane's edges
        (a drag goes on there); None: the plane is seen edge on, or lies behind."""
        back = invert(self.matrix(width, height))
        if back is None:
            return None
        nx, ny = 2 * px / max(1.0, width) - 1, 1 - 2 * py / max(1.0, height)
        a, b = _apply(back, (nx, ny, -1.0, 1.0)), _apply(back, (nx, ny, 1.0, 1.0))
        a3 = (a[0] / a[3], a[1] / a[3], a[2] / a[3])
        b3 = (b[0] / b[3], b[1] / b[3], b[2] / b[3])
        if abs(b3[2] - a3[2]) < 1e-9:
            return None
        t = (depth * self.gap - a3[2]) / (b3[2] - a3[2])
        if not 0 <= t <= 1:
            return None
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        return a3[0] + (b3[0] - a3[0]) * t + cx, cy - (a3[1] + (b3[1] - a3[1]) * t)

    def order(self, count: int, width: float, height: float) -> list[int]:
        """The planes from the far side to the near one, as the camera stands."""
        back = invert(self.matrix(width, height))
        eye = 0.0
        if back is not None:
            p = _apply(back, (0.0, 0.0, -1.0, 1.0))
            eye = p[2] / p[3]
        front = math.cos(math.radians(self.yaw)) * math.cos(math.radians(self.pitch)) >= 0
        return sorted(range(count), key=lambda k: (-abs(k * self.gap - eye), k if front else -k))

    def hits(
        self,
        px: float,
        py: float,
        shown: Sequence[bool],
        rect: Rect,
        width: float,
        height: float,
    ) -> list[tuple[int, float, float]]:
        """``(depth, x, y)`` of every shown plane under this place, the nearest first; only
        points inside a plane count."""
        out = []
        for k in reversed(self.order(len(shown), width, height)):
            if not shown[k]:
                continue
            at = self.under(px, py, k, rect, width, height)
            if at is None:
                continue
            x, y = at
            if rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]:
                out.append((k, x, y))
        return out
