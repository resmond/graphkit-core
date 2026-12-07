"""The variants tools (no Qt): list a work item's matrices and dry-run one. Nothing here runs
code: a dry run reads the matrix file and says what would run, with an estimate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from graphkit_core.tools import ToolSpec, grouped
from graphkit_core.variants.matrix import MatrixError, load_matrix, matrices, plan
from graphkit_core.work_items.store import WorkItemStore

ITEM_ID = {"type": "string", "description": "A work item id, as list_work_items gives it."}


def variant_tools(store: Callable[[], WorkItemStore]) -> list[ToolSpec]:
    def list_variant_matrices(id: str) -> dict[str, Any]:  # noqa: A002
        s = store()
        s.item(id)
        out = []
        for path in matrices(s.root / id):
            try:
                m = load_matrix(path)
                out.append({"name": m.name, "title": m.title, "runs": m.runs, "file": str(path)})
            except MatrixError as exc:
                out.append({"name": path.stem, "file": str(path), "problem": str(exc)})
        return {"work_item": id, "matrices": out}

    def plan_variants(id: str, name: str) -> dict[str, Any]:  # noqa: A002
        s = store()
        s.item(id)
        path = s.root / id / "variants" / f"{name}.toml"
        if not path.is_file():
            raise MatrixError(f"no matrix {name!r} in work item {id}")
        return plan(load_matrix(path)).describe()

    return grouped(
        "variants",
        [
            ToolSpec(
                "list_variant_matrices",
                "A work item's variant matrices (variants of some code run on a set of inputs, "
                "with repeats): name, title and number of runs, or what is wrong with a file.",
                list_variant_matrices,
                {
                    "type": "object",
                    "properties": {"id": ITEM_ID},
                    "required": ["id"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                "plan_variants",
                "Dry-run a variant matrix: the variants, inputs, repeats and measures, how many "
                "runs, the first commands, and an estimate. Runs nothing.",
                plan_variants,
                {
                    "type": "object",
                    "properties": {"id": ITEM_ID, "name": {"type": "string"}},
                    "required": ["id", "name"],
                    "additionalProperties": False,
                },
            ),
        ],
    )
