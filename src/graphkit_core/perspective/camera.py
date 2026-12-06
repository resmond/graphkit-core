"""The camera: where a perspective looks from, and the projection every renderer shares.

Positions are world coordinates (x, y, z) from the arrangement. The camera orbits a **target**
point: **yaw** turns about the y axis, **pitch** about the x axis, both in degrees. Face-on to
x-y (yaw 0, pitch 0, orthographic) a node's screen position is its world (x, y), so a flat
arrangement looks as it would in 2D; a 90° yaw shows z across the screen in place of x.

``project`` is the one projection: a 2D renderer draws its result, and a 3D renderer can use
the same camera values for its own camera instead.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

PROJECTIONS = ("orthographic", "perspective")
# named viewpoints: (yaw, pitch) in degrees
VIEWPOINTS = {
    "face-xy": (0.0, 0.0),  # front: x across, y down, z away from the viewer
    "face-zy": (90.0, 0.0),  # side: z across, y down
    "face-xz": (0.0, 90.0),  # top: x across, z down
    "oblique": (35.0, 20.0),
}
DISTANCE = 2000.0  # perspective projection: the camera's distance from the target


@dataclass(frozen=True)
class Camera:
    yaw: float = 0.0
    pitch: float = 0.0
    projection: str = "orthographic"
    distance: float = DISTANCE
    target: str | tuple[str, ...] = "focus"  # "focus", "all", or node ids
    fade_end_on: bool = True  # edges and axis labels fade as they turn to point at the viewer

    @classmethod
    def at(cls, viewpoint: str, **kw) -> Camera:
        yaw, pitch = VIEWPOINTS[viewpoint]
        return cls(yaw, pitch, **kw)

    def pivot(self, yaw: float = 0.0, pitch: float = 0.0) -> Camera:
        """This camera orbited by ``yaw`` and ``pitch`` degrees (pitch kept within ±90)."""
        return replace(
            self, yaw=(self.yaw + yaw) % 360.0, pitch=max(-90.0, min(90.0, self.pitch + pitch))
        )

    def toward(self, other: Camera, t: float) -> Camera:
        """The camera ``t`` of the way (0 to 1) to ``other``, turning the short way round."""
        dyaw = (other.yaw - self.yaw + 180.0) % 360.0 - 180.0
        return replace(
            other,
            yaw=(self.yaw + dyaw * t) % 360.0,
            pitch=self.pitch + (other.pitch - self.pitch) * t,
            distance=self.distance + (other.distance - self.distance) * t,
        )

    @property
    def viewpoint(self) -> str | None:
        """The named viewpoint this camera is at, if any."""
        for name, (yaw, pitch) in VIEWPOINTS.items():
            if abs((self.yaw - yaw + 180) % 360 - 180) < 1e-6 and abs(self.pitch - pitch) < 1e-6:
                return name
        return None


@dataclass(frozen=True)
class Projected:
    x: float  # screen position (scene units; y down)
    y: float
    depth: float  # distance into the screen from the target's plane: larger is farther
    scale: float  # size factor from the perspective projection (1.0 when orthographic)


def project(
    position: tuple[float, float, float],
    camera: Camera,
    target: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> Projected:
    """Where ``position`` appears through ``camera`` orbiting ``target``."""
    x, y, z = (p - t for p, t in zip(position, target, strict=True))
    yaw, pitch = math.radians(camera.yaw), math.radians(camera.pitch)
    x1 = x * math.cos(yaw) + z * math.sin(yaw)
    z1 = -x * math.sin(yaw) + z * math.cos(yaw)
    y2 = y * math.cos(pitch) + z1 * math.sin(pitch)
    z2 = -y * math.sin(pitch) + z1 * math.cos(pitch)
    f = 1.0
    if camera.projection == "perspective":
        f = camera.distance / max(camera.distance + z2, 0.1 * camera.distance)
    return Projected(x1 * f + target[0], y2 * f + target[1], z2, f)


END_ON_FLOOR = 0.15  # the least of an edge's opacity kept when it points straight at the viewer


def foreshortening(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    camera: Camera,
    target: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> float:
    """How much of the segment a-b the camera sees: its projected length over its length
    (1 across the screen, 0 pointing at the viewer; a zero-length segment counts as 1)."""
    length = math.dist(a, b)
    if length < 1e-9:
        return 1.0
    pa, pb = project(a, camera, target), project(b, camera, target)
    scale = (pa.scale + pb.scale) / 2
    return min(1.0, math.hypot(pb.x - pa.x, pb.y - pa.y) / (length * scale))


def end_on_opacity(factor: float) -> float:
    """The opacity factor for an edge or label seen ``factor`` (foreshortening) end-on."""
    return END_ON_FLOOR + (1.0 - END_ON_FLOOR) * factor
