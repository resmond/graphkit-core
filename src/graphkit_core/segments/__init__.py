"""Layout segments: placing methods that all answer in one form, so that they can be joined.

A segment is a plain function: items, a size for each and options in, a ``Shape`` out. Two groups
are known: grouping layouts, where place says what belongs together, and linking layouts, where
place follows the links or the order. Layered flow, a linking layout, is the first one here
(experimental).
"""

from graphkit_core.segments.flow import flow
from graphkit_core.segments.form import Course, Join, Shape

__all__ = ["Course", "Join", "Shape", "flow"]
