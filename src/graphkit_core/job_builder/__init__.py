"""The job builder: from a work item to a job definition, built from reusable parts.

``parts`` (the parts catalog as files), ``draft`` (the draft and saving it) and ``tools`` (the
tools over both). The builder's UI lives in each host; the client for codegraph's runner comes
later (qt-graphkit ``docs/plan.md``,
"Queued: job builder").
"""

from graphkit_core.job_builder.parts import (
    KINDS,
    ORIGINS,
    Part,
    PartsCatalog,
    PartsError,
    PartVersion,
    parse_ref,
    project_places,
)
from graphkit_core.job_builder.tools import part_tools

__all__ = [
    "KINDS",
    "ORIGINS",
    "Part",
    "PartVersion",
    "PartsCatalog",
    "PartsError",
    "parse_ref",
    "part_tools",
    "project_places",
]
