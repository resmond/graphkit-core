"""Variants against inputs (no Qt): a matrix of runs, and its dry run.

A work item that compares candidate fixes runs several **variants** of some code (each one a
revision of a repository, with at most one patch on top) on a set of **inputs** (files), each
run **repeated** a few times, and reads **measures** from every run. This module reads such a
matrix from a TOML file beside the work item and plans it: every run, the command it would be,
and an estimate. Nothing here runs anything; making variants and running them is the runner's
part (``run`` effect, the person approving each start).

``<work item>/variants/<name>.toml``::

    title = "importCSG fixes for #31390"
    repository = "~/src/FreeCAD-importcsg-31390"   # where variants are made from (git)
    revision = "6019e3cd64"                         # default for every variant
    repeats = 3
    summary = "best"                                # best | median, of each run's measures
    timeout = 300                                   # seconds, per run
    command = ["FreeCADCmd", "{matrix_dir}/import_one.py", "{root}", "{input}"]
    paths = ["src/Mod/OpenSCAD"]                    # optional: copy only these (see below)
    build = "~/src/FreeCAD/build"                   # optional: the build they run on

    [env]                                           # optional: added to each run's environment
    FREECAD_USER_HOME = "{tmp}"

    [[variants]]
    name = "base"                                   # the revision as it is

    [[variants]]
    name = "b"
    patch = "patches/b.diff"                        # relative to this file
    note = "checkObjShape: obj.recompute(True)"

    [[variants]]
    name = "fix"
    changes = "fix/importcsg-31390"                 # or a patch from git: what this commit
    from = "~/src/FreeCAD-importcsg-31390"          #   changed (or a range a..b), in this
                                                    #   checkout (default: the repository)

    [inputs]
    files = ["inputs/*.csg", "large/*.csg"]         # globs, relative to this file; sorted

    [[axes]]                                        # optional: settings crossed with inputs
    name = "legacy"                                 # a placeholder, {legacy}, in [env] or
    values = ["off", "on"]                          #   the command

    [[measures]]
    name = "volume"                                 # read from the run's output

    [[measures]]
    name = "import_seconds"
    kind = "time"                                   # time | value; see below

The command is a list of arguments, never a shell line. Placeholders: ``{root}`` (the variant's
checkout, made by the runner), ``{input}`` (an input's absolute path), ``{matrix_dir}``,
``{variant}``, ``{repeat}`` (1 to ``repeats``) and ``{tmp}`` (an empty directory of the run's own,
removed after it). The same placeholders work in ``[env]`` values; ``{input}`` must appear in
the command or in ``[env]`` (a program that cannot take arguments, such as FreeCADCmd running a
script, reads it from the environment).

A variant's change is a ``patch`` file, or ``changes``: the change a commit made (``<rev>``,
its diff against its parent) or a range (``<a>..<b>``), read with git from ``from`` (default:
the repository) and applied on the variant's revision; with ``paths``, only within them. A
run keeps the diff it was started with, so a branch that moves later does not change it.

An **axis** is a setting every input is run with, once per value (a preference, a flag): its
name is a placeholder for the command or ``[env]``. With axes, every input is run once per
combination of their values, and each combination is a row of its own in the comparison,
``<input> [legacy=on]``; one matrix and one table, rather than one matrix per setting.

A variant's root is a copy of the repository at the variant's revision with its patch applied:
with ``paths``, only those paths (a module, run on an existing build, e.g. first on its
``sys.path``); without, a whole worktree. A copy runs on a build made from some other revision,
so the runner records the build's revision (``build``: a checkout, or a CMake build directory
whose source is one; by default the repository) and notes variants at another revision. Every
run also measures ``seconds`` (wall
time) and ``ok`` (exit status 0, no timeout). Other measures come from the run's output: a line
``MEASURE {"volume": 1080.0}`` (a JSON object after the word), the last such value winning.
A measure's ``kind`` says how to compare it: a ``value`` (the default) should agree across
variants, so the comparison marks inputs where it does not; a ``time`` always varies a little,
so it is not marked. A name ending in ``seconds`` is a time unless ``kind`` says otherwise.

Estimates come from earlier runs' records when given (the mean seconds of the same variant and
input), else they are unknown and only the worst case (``timeout`` per run) is given.
"""

from __future__ import annotations

import glob
import re
import statistics
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.versioned import slug

DIR_NAME = "variants"
AXIS_NAME = re.compile(r"[a-z][a-z0-9_]*")  # a placeholder: {legacy}
SUMMARIES = ("best", "median")
PLACEHOLDERS = ("root", "input", "matrix_dir", "variant", "repeat", "tmp")
BUILT_IN = ("seconds", "ok")
MEASURE_PREFIX = "MEASURE "
KINDS = ("value", "time")  # how a measure is compared across variants
MAX_RUNS = 10_000
_KEYS = {
    "title",
    "repository",
    "revision",
    "repeats",
    "summary",
    "timeout",
    "command",
    "variants",
    "inputs",
    "measures",
    "paths",
    "env",
    "build",
    "axes",
}


class MatrixError(ValueError):
    """A matrix file that cannot be planned, with what is wrong."""


@dataclass(frozen=True)
class Variant:
    name: str
    revision: str
    patch: Path | None = None
    note: str = ""
    changes: str | None = None  # a commit (its diff against its parent) or a range a..b
    source: Path | None = None  # the checkout ``changes`` is read from (None: the repository)


@dataclass(frozen=True)
class Matrix:
    name: str
    path: Path
    title: str
    repository: Path
    command: tuple[str, ...]
    variants: tuple[Variant, ...]
    inputs: tuple[Path, ...]
    measures: tuple[str, ...] = ()
    repeats: int = 1
    summary: str = "best"
    timeout: float = 300.0
    paths: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()
    timing: tuple[str, ...] = ()  # the measures that are times (not marked when they differ)
    build: Path | None = None  # the build a path copy runs on (None: the repository)
    axes: tuple[tuple[str, tuple[str, ...]], ...] = ()  # (name, values) per axis

    @property
    def runs(self) -> int:
        return len(self.variants) * len(self.inputs) * len(self.settings()) * self.repeats

    def settings(self) -> list[dict[str, str]]:
        """Every combination of the axes' values ([{}] without axes), the first axis slowest."""
        combos: list[dict[str, str]] = [{}]
        for name, values in self.axes:
            combos = [{**c, name: v} for c in combos for v in values]
        return combos

    def rows(self) -> list[str]:
        """The comparison's rows: every input, once per setting."""
        return [row(item, s) for item in self.inputs for s in self.settings()]


def row(item: Path | str, setting: Mapping[str, str] | None = None) -> str:
    """An input with its setting, as the comparison names it: ``<input> [legacy=on]``."""
    if not setting:
        return str(item)
    return f"{item} [{', '.join(f'{k}={v}' for k, v in setting.items())}]"


@dataclass(frozen=True)
class Run:
    variant: str
    input: Path
    repeat: int
    argv: tuple[str, ...]
    env: tuple[tuple[str, str], ...] = ()  # the [env] additions, filled for this run
    setting: tuple[tuple[str, str], ...] = ()  # the axes' values for this run


@dataclass(frozen=True)
class Plan:
    matrix: Matrix
    runs: tuple[Run, ...]
    known_seconds: float = 0.0  # summed estimates of the runs that have one
    unknown: int = 0  # runs with no earlier record
    worst_seconds: float = 0.0  # every run at its timeout
    notes: tuple[str, ...] = field(default_factory=tuple)

    def describe(self) -> dict[str, Any]:
        m = self.matrix
        return {
            "matrix": m.name,
            "title": m.title,
            "file": str(m.path),
            "repository": str(m.repository),
            "variants": [
                {
                    "name": v.name,
                    "revision": v.revision,
                    **({"patch": str(v.patch)} if v.patch else {}),
                    **({"changes": v.changes} if v.changes else {}),
                    **({"from": str(v.source)} if v.source else {}),
                    **({"note": v.note} if v.note else {}),
                }
                for v in m.variants
            ],
            "inputs": [str(i) for i in m.inputs],
            **({"axes": {a: list(vs) for a, vs in m.axes}} if m.axes else {}),
            "roots": f"copies of {list(m.paths)}" if m.paths else "whole worktrees",
            **({"build": str(m.build)} if m.build else {}),
            **({"env": dict(m.env)} if m.env else {}),
            "repeats": m.repeats,
            "summary": m.summary,
            "measures": [*BUILT_IN, *m.measures],
            **({"times": ["seconds", *m.timing]} if m.timing else {}),
            "runs": len(self.runs),
            "estimate": {
                "seconds_known": round(self.known_seconds, 1),
                "runs_without_estimate": self.unknown,
                "worst_case_seconds": round(self.worst_seconds, 1),
            },
            "first_runs": [_first(r) for r in self.runs[:3]],
            "notes": list(self.notes),
        }


def _first(r: Run) -> Any:
    """One run as the dry run shows it: its command, and its environment when [env] adds one
    (``{input}`` may be named only there, so the commands alone would all read the same), and
    its setting with axes."""
    if not (r.env or r.setting):
        return list(r.argv)
    return {
        "argv": list(r.argv),
        **({"env": dict(r.env)} if r.env else {}),
        **({"setting": dict(r.setting)} if r.setting else {}),
    }


def _expand(path: str, base: Path) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() else (base / p)


def load_matrix(path: Path) -> Matrix:
    """Read and check a matrix file; MatrixError says what is wrong."""
    path = Path(path)
    where = path.name
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise MatrixError(f"{where}: {exc.strerror or exc}") from None
    except tomllib.TOMLDecodeError as exc:
        raise MatrixError(f"{where}: not TOML ({exc})") from None
    return matrix_from_dict(data, path)


def matrix_from_dict(data: Mapping[str, Any], path: Path) -> Matrix:
    where, base = path.name, path.parent
    if unknown := sorted(set(data) - _KEYS):
        raise MatrixError(f"{where}: unknown keys {unknown} (allowed: {sorted(_KEYS)})")
    for key in ("repository", "command", "variants", "inputs"):
        if key not in data:
            raise MatrixError(f"{where}: {key} is missing")
    repository = _expand(_str(data, "repository", where), base)
    revision = data.get("revision", "HEAD")
    if not isinstance(revision, str) or not revision:
        raise MatrixError(f"{where}: revision is a git revision (text)")

    command = data["command"]
    if not (isinstance(command, list) and command and all(isinstance(a, str) for a in command)):
        raise MatrixError(f"{where}: command is a list of arguments (text), not a shell line")
    axes = _axes(data.get("axes", []), where)
    names = (*PLACEHOLDERS, *(a for a, _ in axes))
    for arg in command:
        _check_placeholders(arg, f"{where}: command argument {arg!r}", names)

    paths = data.get("paths", [])
    if not isinstance(paths, list) or not all(isinstance(p, str) and p.strip() for p in paths):
        raise MatrixError(f"{where}: paths is a list of repository paths")
    for p in paths:
        if Path(p).is_absolute() or ".." in Path(p).parts:
            raise MatrixError(f"{where}: paths {p!r}: relative to the repository, without '..'")
    build = _expand(_str(data, "build", where), base) if "build" in data else None
    env = data.get("env", {})
    if not isinstance(env, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in env.items()
    ):
        raise MatrixError(f"{where}: [env] maps names to text")
    for k, v in env.items():
        _check_placeholders(v, f"{where}: env {k}", names)
    if not any("{input}" in a for a in [*command, *env.values()]):
        raise MatrixError(f"{where}: neither the command nor [env] names {{input}}")
    for a, _ in axes:
        if not any(f"{{{a}}}" in t for t in [*command, *env.values()]):
            raise MatrixError(f"{where}: axis {a!r} is named neither in the command nor in [env]")

    variants = _variants(data["variants"], revision, base, where)
    inputs = _inputs(data["inputs"], base, where)
    measures, timing = _measures(data.get("measures", []), where)

    repeats = data.get("repeats", 1)
    if not isinstance(repeats, int) or isinstance(repeats, bool) or not 1 <= repeats <= 100:
        raise MatrixError(f"{where}: repeats is 1 to 100")
    summary = data.get("summary", "best")
    if summary not in SUMMARIES:
        raise MatrixError(f"{where}: summary is one of {', '.join(SUMMARIES)}")
    timeout = data.get("timeout", 300)
    if not isinstance(timeout, int | float) or isinstance(timeout, bool) or timeout <= 0:
        raise MatrixError(f"{where}: timeout is a number of seconds above 0")

    m = Matrix(
        name=path.stem,
        path=path,
        title=str(data.get("title") or path.stem),
        repository=repository,
        command=tuple(command),
        variants=variants,
        inputs=inputs,
        measures=measures,
        repeats=repeats,
        summary=summary,
        timeout=float(timeout),
        paths=tuple(p.strip().rstrip("/") for p in paths),
        env=tuple(env.items()),
        timing=timing,
        build=build,
        axes=axes,
    )
    if m.runs > MAX_RUNS:
        raise MatrixError(f"{where}: {m.runs} runs; at most {MAX_RUNS} in one matrix")
    return m


def _check_placeholders(text: str, where: str, names: Iterable[str] = PLACEHOLDERS) -> None:
    names = tuple(names)
    try:
        text.format(**dict.fromkeys(names, ""))
    except (KeyError, IndexError, ValueError) as exc:
        raise MatrixError(f"{where}: placeholders are {', '.join(names)} ({exc})") from None


def _axes(items: Any, where: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if not isinstance(items, list):
        raise MatrixError(f"{where}: [[axes]] is a list of tables")
    out: list[tuple[str, tuple[str, ...]]] = []
    for i, a in enumerate(items, 1):
        if not isinstance(a, dict) or set(a) != {"name", "values"}:
            raise MatrixError(f"{where}: axis {i}: a table with name and values")
        name = _str(a, "name", f"{where}: axis {i}")
        if not AXIS_NAME.fullmatch(name):
            raise MatrixError(f"{where}: axis {name!r}: lower case letters, digits and _")
        if name in PLACEHOLDERS or name in (n for n, _ in out):
            raise MatrixError(f"{where}: axis {name!r} is a placeholder already, or given twice")
        values = a["values"]
        if (
            not isinstance(values, list)
            or not values
            or not all(isinstance(v, str) and v for v in values)
            or len(set(values)) != len(values)
        ):
            raise MatrixError(f"{where}: axis {name!r}: values is a list of different texts")
        out.append((name, tuple(values)))
    return tuple(out)


def _str(data: Mapping[str, Any], key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise MatrixError(f"{where}: {key} is text")
    return value


def _variants(items: Any, revision: str, base: Path, where: str) -> tuple[Variant, ...]:
    if not isinstance(items, list) or not items:
        raise MatrixError(f"{where}: [[variants]]: at least one")
    out: list[Variant] = []
    for i, v in enumerate(items, 1):
        w = f"{where}: variant {i}"
        if not isinstance(v, dict):
            raise MatrixError(f"{w}: a table")
        if unknown := sorted(set(v) - {"name", "revision", "patch", "note", "changes", "from"}):
            raise MatrixError(f"{w}: unknown keys {unknown}")
        name = _str(v, "name", w)
        if slug(name, default="") != name:
            raise MatrixError(f"{w}: name {name!r}: lower case, digits and '-' only")
        patch = _expand(_str(v, "patch", w), base) if "patch" in v else None
        if patch is not None and not patch.is_file():
            raise MatrixError(f"{w} ({name}): no patch file {patch}")
        changes = _str(v, "changes", f"{w} ({name})") if "changes" in v else None
        if changes is not None and patch is not None:
            raise MatrixError(f"{w} ({name}): a patch or changes, not both")
        if changes is not None and (changes.startswith("-") or changes.count("..") > 1):
            raise MatrixError(f"{w} ({name}): changes is a revision or a range a..b")
        if "from" in v and changes is None:
            raise MatrixError(f"{w} ({name}): from goes with changes")
        source = _expand(_str(v, "from", f"{w} ({name})"), base) if "from" in v else None
        rev = v.get("revision", revision)
        if not isinstance(rev, str) or not rev:
            raise MatrixError(f"{w} ({name}): revision is text")
        out.append(Variant(name, rev, patch, str(v.get("note", "")), changes, source))
    names = [v.name for v in out]
    if dupes := sorted({n for n in names if names.count(n) > 1}):
        raise MatrixError(f"{where}: variant names twice: {dupes}")
    return tuple(out)


def _inputs(table: Any, base: Path, where: str) -> tuple[Path, ...]:
    if not isinstance(table, dict) or set(table) != {"files"}:
        raise MatrixError(f"{where}: [inputs] has files = [globs]")
    patterns = table["files"]
    if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
        raise MatrixError(f"{where}: inputs.files is a list of globs")
    found: dict[Path, None] = {}
    for pattern in patterns:
        matches = sorted(Path(p) for p in glob.glob(str(_expand(pattern, base)), recursive=True))
        files = [p for p in matches if p.is_file()]
        if not files:
            raise MatrixError(f"{where}: inputs.files {pattern!r} matches no file")
        found.update(dict.fromkeys(files))
    return tuple(found)


def _measures(items: Any, where: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The measures' names, and those of them that are times."""
    if not isinstance(items, list):
        raise MatrixError(f"{where}: [[measures]] is a list of tables")
    names: list[str] = []
    timing: list[str] = []
    for i, m in enumerate(items, 1):
        if not isinstance(m, dict) or "name" not in m or not set(m) <= {"name", "kind"}:
            raise MatrixError(f"{where}: measure {i}: a table with name, and kind if wanted")
        name = _str(m, "name", f"{where}: measure {i}")
        if name in BUILT_IN or name in names:
            raise MatrixError(f"{where}: measure {name!r} is built in or given twice")
        kind = m.get("kind", "time" if name.endswith("seconds") else "value")
        if kind not in KINDS:
            raise MatrixError(f"{where}: measure {name!r}: kind is one of {', '.join(KINDS)}")
        names.append(name)
        if kind == "time":
            timing.append(name)
    return tuple(names), tuple(timing)


def _values(
    m: Matrix,
    variant: Variant,
    item: Path,
    repeat: int,
    root: Path,
    tmp: Path | None,
    setting: Mapping[str, str] | None = None,
) -> dict[str, str]:
    return {
        **(setting or {}),
        "root": str(root),
        "input": str(item),
        "matrix_dir": str(m.path.parent),
        "variant": variant.name,
        "repeat": str(repeat),
        "tmp": str(tmp) if tmp else "{tmp}",
    }


def argv(
    m: Matrix,
    variant: Variant,
    item: Path,
    repeat: int,
    root: Path,
    tmp: Path | None = None,
    setting: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """One run's command, with its placeholders filled (``{tmp}`` stays until there is one)."""
    values = _values(m, variant, item, repeat, root, tmp, setting)
    return tuple(a.format(**values) for a in m.command)


def run_env(
    m: Matrix,
    variant: Variant,
    item: Path,
    repeat: int,
    root: Path,
    tmp: Path | None = None,
    setting: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """The ``[env]`` additions of one run, placeholders filled."""
    values = _values(m, variant, item, repeat, root, tmp, setting)
    return {k: v.format(**values) for k, v in m.env}


def plan(
    m: Matrix,
    roots: Mapping[str, Path] | None = None,
    history: Iterable[Mapping[str, Any]] = (),
) -> Plan:
    """Every run of ``m`` (variants, then inputs, then settings, then repeats), with estimates.

    ``roots``: where each variant's checkout will be (default ``<repository>-variants/<name>``,
    a placeholder until the runner makes them). ``history``: earlier run records (``variant``,
    ``input``, ``seconds``, and ``axes`` when the matrix has them).
    """
    roots = dict(roots or {})
    seen: dict[tuple[str, str], list[float]] = {}
    for rec in history:
        try:
            key = (str(rec["variant"]), row(str(rec["input"]), rec.get("axes")))
            seen.setdefault(key, []).append(float(rec["seconds"]))
        except (KeyError, TypeError, ValueError):
            continue
    runs: list[Run] = []
    known, unknown = 0.0, 0
    for v in m.variants:
        root = roots.get(v.name) or m.repository.with_name(f"{m.repository.name}-variants") / v.name
        for item in m.inputs:
            for setting in m.settings():
                times = seen.get((v.name, row(item, setting)))
                for r in range(1, m.repeats + 1):
                    env = tuple(run_env(m, v, item, r, root, None, setting).items())
                    args = argv(m, v, item, r, root, None, setting)
                    runs.append(Run(v.name, item, r, args, env, tuple(setting.items())))
                    if times:
                        known += statistics.fmean(times)
                    else:
                        unknown += 1
    notes = []
    if unknown and known:
        notes.append(f"{unknown} runs have no earlier record: the estimate covers the others")
    if not (m.repository / ".git").exists():
        notes.append(f"{m.repository} is not a git checkout: variants cannot be made from it")
    return Plan(m, tuple(runs), known, unknown, m.timeout * len(runs), tuple(notes))


def matrices(work_item_dir: Path) -> list[Path]:
    """The matrix files of a work item, by name."""
    return sorted((Path(work_item_dir) / DIR_NAME).glob("*.toml"))


def summarise(values: list[float], how: str) -> float | None:
    """Best (the least) or median of a run's repeats; None without values."""
    if not values:
        return None
    return min(values) if how == "best" else statistics.median(values)
