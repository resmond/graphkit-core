"""The variants tools (no Qt): write a work item's matrix, dry-run it, run it (the person
approves each start), follow and stop runs, compare a run, and keep the comparison as a
material."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from graphkit_core.tools import ToolSpec, Words, counted, detail, grouped, named
from graphkit_core.variants import compare as cmp
from graphkit_core.variants import runner
from graphkit_core.variants.matrix import (
    DIR_NAME,
    MatrixError,
    load_matrix,
    matrices,
    matrix_from_dict,
    plan,
)
from graphkit_core.versioned import slug
from graphkit_core.work_items.materials import Materials
from graphkit_core.work_items.store import WorkItemStore, title_of

ITEM_ID = {"type": "string", "description": "A work item id, as list_work_items gives it."}
NAME = {"type": "string", "description": "The matrix's name (its file name without .toml)."}
RUN = {"type": "string", "description": "A run id, as variant_runs gives it."}
MAX_FILE_CHARS = 200_000


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


def check_matrix_files(
    variants_dir: Path, name: str, toml: str, files: list[dict[str, str]]
) -> list[tuple[Path, str]]:
    """Where each file of a matrix goes, checked: the matrix as ``<name>.toml``, the others
    (patches, scripts) under ``<name>/``, all inside the work item's ``variants/``."""
    if slug(name, default="") != name:
        raise MatrixError(f"name {name!r}: lower case, digits and '-' only")
    out = [(variants_dir / f"{name}.toml", toml)]
    for f in files:
        rel = Path(f["path"])
        if rel.is_absolute() or ".." in rel.parts or not rel.parts:
            raise MatrixError(f"file {f['path']!r}: a path under {name}/, without '..'")
        if rel.parts[0] != name:
            rel = Path(name, *rel.parts)
        if len(f["text"]) > MAX_FILE_CHARS:
            raise MatrixError(f"file {rel}: more than {MAX_FILE_CHARS} characters")
        out.append((variants_dir / rel, f["text"]))
    return out


def variant_tools(
    store: Callable[[], WorkItemStore],
    materials: Callable[[], Materials] | None = None,
    author: Callable[[], str] = lambda: "",
    made_with: Callable[[], str] = lambda: "",
    runs_dir: Callable[[], Path | None] = lambda: None,
) -> list[ToolSpec]:
    def item_dir(id: str) -> Path:  # noqa: A002
        s = store()
        s.item(id)
        return s.root / id

    def matrix_path(id: str, name: str) -> Path:  # noqa: A002
        path = item_dir(id) / DIR_NAME / f"{name}.toml"
        if not path.is_file():
            raise MatrixError(f"no matrix {name!r} in work item {id}")
        return path

    def list_variant_matrices(id: str) -> dict[str, Any]:  # noqa: A002
        out = []
        for path in matrices(item_dir(id)):
            try:
                m = load_matrix(path)
                out.append({"name": m.name, "title": m.title, "runs": m.runs, "file": str(path)})
            except MatrixError as exc:
                out.append({"name": path.stem, "file": str(path), "problem": str(exc)})
        return {"work_item": id, "matrices": out}

    def plan_variants(id: str, name: str) -> dict[str, Any]:  # noqa: A002
        m = load_matrix(matrix_path(id, name))
        return with_changes(m, plan(m, history=runner.history(id, name, runs_dir())).describe())

    def save_variant_matrix(
        id: str,  # noqa: A002
        name: str,
        toml: str,
        files: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        vdir = item_dir(id) / DIR_NAME
        placed = check_matrix_files(vdir, name, toml, files or [])
        try:
            data = tomllib.loads(toml)
        except tomllib.TOMLDecodeError as exc:
            raise MatrixError(f"{name}.toml: not TOML ({exc})") from None
        # Check before writing: patches named by the matrix must be among the files given or
        # already there.
        given = {p.resolve() for p, _ in placed[1:]}
        for v in data.get("variants") or []:
            if isinstance(v, dict) and isinstance(v.get("patch"), str):
                target = (vdir / v["patch"]).resolve()
                if target not in given and not target.is_file():
                    raise MatrixError(f"variant {v.get('name')}: no patch {v['patch']} given")
        written = []
        for path, text in placed:
            path.parent.mkdir(parents=True, exist_ok=True)
            existed = path.exists()
            path.write_text(text, encoding="utf-8")
            written.append({"file": str(path.relative_to(vdir)), "replaced": existed})
        try:
            m = matrix_from_dict(data, vdir / f"{name}.toml")
        except MatrixError as exc:
            return {"saved": written, "problem": str(exc)}
        return {"saved": written, "matrix": with_changes(m, plan(m).describe())}

    def with_changes(m: Any, described: dict[str, Any]) -> dict[str, Any]:
        """The dry run, with what each variant's git changes resolve to (or why not)."""
        notes = list(described.get("notes", []))
        for v in m.variants:
            if v.changes is None:
                continue
            try:
                diff, came = runner.changes_diff(m, v)
            except runner.RunError as exc:
                notes.append(str(exc))
                continue
            files = diff.count(b"diff --git ")
            notes.append(
                f"variant {v.name}: {v.changes} = {came['base'][:10]}..{came['tip'][:10]}, "
                f"{files} file{'s' if files != 1 else ''} changed"
            )
        return {**described, "notes": notes}

    def run_variants(id: str, name: str, when: str = "now") -> dict[str, Any]:  # noqa: A002
        m = load_matrix(matrix_path(id, name))
        p = plan(m, history=runner.history(id, name, runs_dir())).describe()
        if when == "later":
            d = runner.new_run(m, id, runs_dir())
            return {
                "started": False,
                "run": d.name,
                "command": runner.command(d),
                "note": "Prepared, not started: run this command later (e.g. in a night "
                "queue); variant_runs follows it like any other run.",
                "plan": p,
            }
        d = runner.start(m, id, runs_dir())
        return {"started": True, "run": d.name, "runs": m.runs, "estimate": p["estimate"]}

    def variant_runs(id: str, name: str = "") -> dict[str, Any]:  # noqa: A002
        item_dir(id)
        return {"work_item": id, "runs": [r.describe() for r in runner.runs(id, name, runs_dir())]}

    def stop_variant_run(id: str, run: str) -> dict[str, Any]:  # noqa: A002
        d = runner.find_run(id, run, runs_dir())
        return {"run": run, "stopping": runner.stop(d)}

    def comparison(id: str, run: str) -> tuple[str, dict[str, Any], runner.RunInfo]:  # noqa: A002
        d = runner.find_run(id, run, runs_dir())
        info = runner.info(d)
        m = runner.run_matrix(d)
        variants = [v.name for v in m.variants]
        inputs = m.rows()  # every input, once per setting of the axes
        result = cmp.compare(
            runner.records(d), variants, inputs, list(m.measures), m.summary, m.timing
        )
        notes = {v.name: v.note for v in m.variants}
        meta = {
            **info.meta,
            "run": run,
            "variants": [
                {**v, "note": notes.get(v["name"], "")} for v in info.meta.get("variants", [])
            ],
            "finished": info.finished,
        }
        return cmp.markdown(result, variants, inputs, meta), result, info

    def compare_variants(id: str, run: str) -> dict[str, Any]:  # noqa: A002
        text, result, info = comparison(id, run)
        return {
            "run": run,
            "state": info.state,
            "done": f"{info.records}/{info.total}",
            "differs": result["differs"],
            "failures": len(result["failures"]),
            "markdown": text,
        }

    def keep_variant_comparison(
        id: str,  # noqa: A002
        run: str,
        summary: str,
        why: str = "",
        title: str = "",
        label: str = "",
    ) -> dict[str, Any]:
        if materials is None:
            raise MatrixError("materials are not available here")
        text, _, info = comparison(id, run)
        if info.state == "running":
            raise MatrixError(f"run {run} is still running: keep it when it has ended")
        backend = made_with()
        m = materials().add(
            id,
            title or f"variants: {info.meta.get('title') or info.meta.get('matrix')}",
            text,
            "md",
            "log",
            {"note": f"variants run {run} of matrix {info.meta.get('matrix')}"},
            why,
            summary,
            author=author(),
            made_with={"backend": backend} if backend else None,
            label=label,
            tags=["variants"],
        )
        return {"material": m.id, "title": m.title}

    def _of(a: Any) -> str:
        return named(title_of(store().root, a["id"]))

    def _save_variant_matrix_words(a: Any) -> Words:
        path = store().root / a["id"] / DIR_NAME / f"{a['name']}.toml"
        what = "Replace" if path.exists() else "Save"
        files = [f["path"] for f in a.get("files") or []]
        return Words(
            f"{what} the variant matrix {named(a['name'])} of {_of(a)}?",
            f"{what} the matrix",
            details=detail(with_files=files),
        )

    def _run_variants_words(a: Any) -> Words:
        m = load_matrix(matrix_path(a["id"], a["name"]))
        runs, more = counted(m.runs, "run"), detail(matrix=m.title, work_item=_of(a))
        what = f"{runs} of {counted(len(m.variants), 'variant')}"
        if a.get("when") == "later":
            return Words(f"Prepare {what}, to start later?", f"Prepare {runs}", details=more)
        return Words(
            f"Run {what}?", f"Start {runs}", "Not now", (*more, "This runs code on this computer.")
        )

    def _stop_variant_run_words(a: Any) -> Words:
        i = runner.info(runner.find_run(a["id"], a["run"], runs_dir()))
        what = named(i.meta.get("title") or i.meta.get("matrix") or a["run"])
        return Words(
            f"Stop the run {what}? {i.records} of {i.total} are done.",
            "Stop the run",
            "Let it go on",
            ("What is done so far is kept.",),
        )

    def _keep_variant_comparison_words(a: Any) -> Words:
        return Words(
            f"Keep the comparison of a run in {_of(a)}?",
            "Keep the comparison",
            details=detail(title=a.get("title"), summary=a["summary"], run=a["run"]),
        )

    specs = [
        ToolSpec(
            "list_variant_matrices",
            "A work item's variant matrices (variants of some code run on a set of inputs, "
            "with repeats): name, title and number of runs, or what is wrong with a file.",
            list_variant_matrices,
            _obj({"id": ITEM_ID}, ["id"]),
        ),
        ToolSpec(
            "plan_variants",
            "Dry-run a variant matrix: the variants, inputs, repeats and measures, how many "
            "runs, the first commands, and an estimate. Runs nothing.",
            plan_variants,
            _obj({"id": ITEM_ID, "name": NAME}, ["id", "name"]),
        ),
        ToolSpec(
            "save_variant_matrix",
            "Write a variant matrix into a work item (variants/<name>.toml) with its files "
            "(patches, the script the command runs) under variants/<name>/; a file of the "
            "same name is replaced. Format: repository, revision, command (a list of "
            "arguments with {root} {input} {matrix_dir} {variant} {repeat} {tmp}), optional "
            "paths (copy only these repository paths into each variant's root, to run on an "
            "existing build; build: that build's directory, to record its revision) and "
            "[env], repeats, summary (best | median), timeout, [[variants]] (name, revision, "
            "patch relative to the .toml or changes: a commit or range a..b read with git "
            "from 'from' (default the repository), note), [inputs] files (globs), [[axes]] (name, "
            "values: every input runs once per value, the name a placeholder for the command "
            "or [env]; one matrix instead of one per setting), [[measures]] (name, kind "
            "time | value; read from 'MEASURE {json}' output lines). Returns the dry run, or "
            "what is wrong. The user approves it.",
            save_variant_matrix,
            _obj(
                {
                    "id": ITEM_ID,
                    "name": NAME,
                    "toml": {"type": "string", "description": "The matrix file's text."},
                    "files": {
                        "type": "array",
                        "items": _obj(
                            {
                                "path": {
                                    "type": "string",
                                    "description": "Relative to the matrix's own folder "
                                    "variants/<name>/, e.g. patches/b.diff.",
                                },
                                "text": {"type": "string"},
                            },
                            ["path", "text"],
                        ),
                    },
                },
                ["id", "name", "toml"],
            ),
            needs_approval=True,
            words=_save_variant_matrix_words,
            effect="write",
        ),
        ToolSpec(
            "run_variants",
            "Run a variant matrix: make each variant (its revision with its patch), run every "
            "input with every variant, repeats included, each with its timeout, and keep one "
            "record per run. Starts in the background and returns a run id at once; follow "
            "it with variant_runs, compare with compare_variants. when=later prepares the "
            "run and returns the command to start it later (for long matrices). Runs code: "
            "the user approves each start.",
            run_variants,
            _obj(
                {
                    "id": ITEM_ID,
                    "name": NAME,
                    "when": {"type": "string", "enum": ["now", "later"]},
                },
                ["id", "name"],
            ),
            needs_approval=True,
            words=_run_variants_words,
            effect="run",
        ),
        ToolSpec(
            "variant_runs",
            "A work item's variant runs (of one matrix if named), newest first: state "
            "(running, finished, stopped, failed, abandoned), runs done of all, when started.",
            variant_runs,
            _obj({"id": ITEM_ID, "name": NAME}, ["id"]),
        ),
        ToolSpec(
            "stop_variant_run",
            "Stop a running variant run after the run in progress; its records so far are kept.",
            stop_variant_run,
            _obj({"id": ITEM_ID, "run": RUN}, ["id", "run"]),
            needs_approval=True,
            words=_stop_variant_run_words,
            effect="run",
        ),
        ToolSpec(
            "compare_variants",
            "Compare a variant run (also while it runs): one table per measure, variants "
            "against inputs, each cell the best or median of the successful repeats; failures "
            "with the last line of their output; inputs where the variants' values differ.",
            compare_variants,
            _obj({"id": ITEM_ID, "run": RUN}, ["id", "run"]),
        ),
    ]
    if materials is not None:
        specs.append(
            ToolSpec(
                "keep_variant_comparison",
                "Keep a variant run's comparison as a material of the work item (tables, "
                "variants with their commits, the machine). Give a one-line summary of what it "
                "shows. Kept private; the user approves it.",
                keep_variant_comparison,
                _obj(
                    {
                        "id": ITEM_ID,
                        "run": RUN,
                        "summary": {"type": "string"},
                        "why": {"type": "string"},
                        "title": {"type": "string"},
                        "label": {"type": "string", "maxLength": 40},
                    },
                    ["id", "run", "summary"],
                ),
                needs_approval=True,
                words=_keep_variant_comparison_words,
                effect="write",
            )
        )
    return grouped("variants", specs)
