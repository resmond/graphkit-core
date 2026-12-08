"""The variants runner (no Qt): make each variant's root, run every cell, keep the records.

A **run** of a matrix lives in its own directory, outside the work item (roots and outputs can
be large; the work item keeps only what a person chooses to keep, such as the comparison)::

    <runs dir>/<work item>/<matrix>-<YYYYmmdd-HHMMSS>/
      matrix.toml          # the matrix as it was started, and its patches beside it
      changes/<variant>.diff  # the diff of a variant given as git changes, at the start
      run.json             # work item, matrix, repository, started, machine, variants' commits,
                           #   the build path copies ran on, and notes (e.g. its revision differs)
      records.jsonl        # one line per repeat: variant, input, repeat, seconds, ok, exit,
                           #   timed_out, measures {}, tail (the output's last lines), and
                           #   axes {} (the setting) when the matrix has axes
      runner.log           # the runner's own progress and errors
      finished.json        # written last: finished, stopped or failed, with the counts
      roots/<variant>/     # removed when the run ends unless kept

Starting a run is the person's decision (the tool's effect is ``run``, approved each time). The
runner is a separate process (``python -m graphkit_core.variants.runner <run dir>``), so a tool
call returns at once and the host can show progress from ``records.jsonl``; ``stop`` ends it.
"""

from __future__ import annotations

import io
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graphkit_core.variants.matrix import (
    MEASURE_PREFIX,
    Matrix,
    MatrixError,
    Variant,
    argv,
    matrix_from_dict,
    run_env,
)
from graphkit_core.variants.matrix import row as row_of
from graphkit_core.versioned import now

RECORDS = "records.jsonl"
RUN_META = "run.json"
FINISHED = "finished.json"
LOG = "runner.log"
PID = "runner.pid"
ROOTS = "roots"
CHANGES = "changes"  # the diffs of variants given as changes, as they were at the start
TAIL_LINES = 20
_RUN_ID = re.compile(r"^[a-z0-9-]+-\d{8}-\d{6}$")


class RunError(RuntimeError):
    """A run that cannot start or go on, with what is wrong."""


def default_runs_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "graphkit" / "variant-runs"


@dataclass(frozen=True)
class RunInfo:
    id: str
    path: Path
    meta: dict[str, Any]
    records: int
    total: int
    state: str  # prepared | running | finished | stopped | failed | abandoned
    finished: dict[str, Any]

    def describe(self) -> dict[str, Any]:
        return {
            "run": self.id,
            "matrix": self.meta.get("matrix"),
            "state": self.state,
            "done": f"{self.records}/{self.total}",
            "started": self.meta.get("started"),
            **({"finished": self.finished} if self.finished else {}),
            **({"notes": self.meta["notes"]} if self.meta.get("notes") else {}),
            "path": str(self.path),
        }


# ---- preparing ---------------------------------------------------------------------------


def _git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    res = subprocess.run(
        ["git", "-C", str(repo), *args], input=data, capture_output=True, check=False
    )
    if res.returncode:
        raise RunError(f"git {' '.join(args)}: {res.stderr.decode(errors='replace').strip()}")
    return res.stdout


def commit_of(repo: Path, revision: str) -> str:
    return _git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()


def make_root(m: Matrix, v: Variant, root: Path) -> dict[str, Any]:
    """The variant's root: ``m.paths`` copied at its revision (or a detached worktree), with
    its patch applied. Returns what was made (commit, kind)."""
    sha = commit_of(m.repository, v.revision)
    if m.paths:
        root.mkdir(parents=True)
        data = _git(m.repository, "archive", "--format=tar", sha, "--", *m.paths)
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(root, filter="data")
        kind = "copy"
    else:
        root.parent.mkdir(parents=True, exist_ok=True)
        _git(m.repository, "worktree", "add", "--detach", str(root), sha)
        kind = "worktree"
    if v.patch is not None:
        res = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(v.patch)],
            cwd=root,
            capture_output=True,
            check=False,
        )
        if res.returncode:
            raise RunError(
                f"variant {v.name}: the patch {v.patch.name} does not apply at {sha[:10]}: "
                f"{res.stderr.decode(errors='replace').strip()}"
            )
    return {"name": v.name, "revision": v.revision, "commit": sha, "root": kind}


def build_info(m: Matrix) -> dict[str, Any] | None:
    """The build that path copies run on, and the revision its source is at now (None for
    whole worktrees, which bring their own). A CMake build directory names its source in
    ``CMakeCache.txt``. The source may have moved since it was built: the revision is the
    best evidence there is, not proof."""
    if not m.paths and m.build is None:
        return None
    where = m.build or m.repository
    source = where
    try:
        for line in (where / "CMakeCache.txt").read_text(errors="replace").splitlines():
            if line.startswith("CMAKE_HOME_DIRECTORY:"):
                source = Path(line.split("=", 1)[1].strip())
                break
    except OSError:
        pass
    try:
        commit: str | None = commit_of(source, "HEAD")
    except RunError:
        commit = None
    return {"path": str(where), "source": str(source), "commit": commit}


def build_notes(build: dict[str, Any] | None, made: list[dict[str, Any]]) -> list[str]:
    """What a person should know about the build against the variants' revisions."""
    if build is None:
        return []
    if not build.get("commit"):
        return [f"the build's revision is unknown ({build['source']} is not a git checkout)"]
    other = [v for v in made if v.get("commit") != build["commit"]]
    if not other:
        return []
    revisions = sorted({str(v["commit"])[:10] for v in other})
    return [
        f"the build ({build['path']}) is at {build['commit'][:10]}, but variant"
        f"{'s' if len(other) > 1 else ''} {', '.join(v['name'] for v in other)} "
        f"{'are' if len(other) > 1 else 'is'} at {', '.join(revisions)}: the copied paths run "
        "on a build of another revision"
    ]


def changes_diff(m: Matrix, v: Variant) -> tuple[bytes, dict[str, Any]]:
    """The diff a variant's ``changes`` name (a commit against its parent, or a range a..b),
    within ``m.paths`` when given; and where it came from. RunError if git cannot say."""
    assert v.changes is not None
    repo = v.source or m.repository
    a, b = v.changes.split("..", 1) if ".." in v.changes else (f"{v.changes}^", v.changes)
    base, tip = commit_of(repo, a), commit_of(repo, b)
    diff = _git(repo, "diff", "--binary", base, tip, "--", *m.paths)
    if not diff.strip():
        where = f" within {', '.join(m.paths)}" if m.paths else ""
        raise RunError(f"variant {v.name}: {v.changes} changes nothing{where}")
    return diff, {"from": str(repo), "changes": v.changes, "base": base, "tip": tip}


def remove_root(m: Matrix, root: Path) -> None:
    if not root.exists():
        return
    if (root / ".git").is_file():  # a worktree: let git forget it too
        subprocess.run(
            ["git", "-C", str(m.repository), "worktree", "remove", "--force", str(root)],
            capture_output=True,
            check=False,
        )
    shutil.rmtree(root, ignore_errors=True)


# ---- one cell ----------------------------------------------------------------------------


def measures_in(output: str) -> dict[str, Any]:
    """``MEASURE {json}`` lines of a run's output; the last value of a name wins."""
    found: dict[str, Any] = {}
    for line in output.splitlines():
        if line.startswith(MEASURE_PREFIX):
            try:
                value = json.loads(line[len(MEASURE_PREFIX) :])
            except ValueError:
                continue
            if isinstance(value, dict):
                found.update(value)
    return found


def run_cell(
    m: Matrix,
    v: Variant,
    item: Path,
    repeat: int,
    root: Path,
    scratch: Path,
    setting: dict[str, str] | None = None,
) -> dict[str, Any]:
    tmp = Path(tempfile.mkdtemp(prefix="run-", dir=scratch))
    args = argv(m, v, item, repeat, root, tmp, setting)
    env = {**os.environ, **run_env(m, v, item, repeat, root, tmp, setting)}
    t0 = time.perf_counter()
    timed_out, code = False, None
    try:
        # Its own session, so a timeout ends the whole process group (wrappers such as
        # ``pixi run`` start the program as a child of their own).
        proc = subprocess.Popen(
            args,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            data, _ = proc.communicate(timeout=m.timeout)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc.pid)
            data, _ = proc.communicate()
        out = data.decode(errors="replace")
    except OSError as exc:
        out = f"cannot start {args[0]}: {exc.strerror or exc}"
    seconds = time.perf_counter() - t0
    shutil.rmtree(tmp, ignore_errors=True)
    found = measures_in(out)
    return {
        "variant": v.name,
        "input": str(item),
        "repeat": repeat,
        "seconds": round(seconds, 4),
        "ok": code == 0 and not timed_out,
        "exit": code,
        "timed_out": timed_out,
        "measures": {k: found[k] for k in m.measures if k in found},
        "tail": out.splitlines()[-TAIL_LINES:],
        **({"axes": dict(setting)} if setting else {}),
    }


def _kill_group(pgid: int) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return
        time.sleep(0.5)


# ---- a whole run -------------------------------------------------------------------------


def new_run(m: Matrix, work_item: str, runs_dir: Path | None = None) -> Path:
    """A run directory with a copy of the matrix and its patches; nothing runs yet."""
    base = (runs_dir or default_runs_dir()) / work_item
    base.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d, n = base / f"{m.name}-{stamp}", 1
    while d.exists():
        n += 1
        d = base / f"{m.name}-{stamp}-{n}"
    d.mkdir()
    shutil.copy2(m.path, d / "matrix.toml")
    for v in m.variants:
        if v.patch is not None:
            if not v.patch.is_relative_to(m.path.parent):
                raise RunError(f"variant {v.name}: the patch is outside the matrix's directory")
            rel = v.patch.relative_to(m.path.parent)
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(v.patch, d / rel)
    changes = {}
    for v in m.variants:
        if v.changes is not None:  # kept as a patch: what was started is what runs
            try:
                diff, changes[v.name] = changes_diff(m, v)
            except RunError:
                shutil.rmtree(d, ignore_errors=True)
                raise
            (d / CHANGES).mkdir(exist_ok=True)
            (d / CHANGES / f"{v.name}.diff").write_bytes(diff)
    meta = {
        "work_item": work_item,
        "matrix": m.name,
        "matrix_file": str(m.path),
        "title": m.title,
        "repository": str(m.repository),
        "started": now(),
        "runs": m.runs,
        "machine": machine(),
        **({"changes": changes} if changes else {}),
    }
    (d / RUN_META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return d


def machine() -> dict[str, Any]:
    cpu = ""
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "system": f"{platform.system()} {platform.release()}",
        "cpu": cpu or platform.processor() or platform.machine(),
        "cores": os.cpu_count(),
    }


def execute(
    run_dir: Path,
    keep_roots: bool = False,
    stopped: Callable[[], bool] = lambda: False,
) -> dict[str, Any]:
    """Run every cell of the run in ``run_dir`` (variants, then inputs, then repeats) and
    write ``finished.json``. The matrix is read from the copy the run was started with, with
    inputs as its ``matrix_file`` named them."""
    meta = json.loads((run_dir / RUN_META).read_text(encoding="utf-8"))
    log = (run_dir / LOG).open("a", encoding="utf-8")

    def say(text: str) -> None:
        log.write(f"{time.strftime('%F %T')} {text}\n")
        log.flush()

    state, counts = "finished", {"runs": 0, "failed": 0}
    roots: dict[str, Path] = {}
    try:
        m = _run_matrix(run_dir, meta)
        commits = []
        for v in m.variants:
            root = run_dir / ROOTS / v.name
            roots[v.name] = root  # first, so a root half made is removed too
            made = make_root(m, v, root)
            commits.append(made)
            say(f"variant {v.name}: {made['root']} made at {made['commit'][:10]}")
        meta["variants"] = commits
        if (build := build_info(m)) is not None:
            meta["build"] = build
            say(f"build: {build['path']} at {(build['commit'] or 'unknown')[:10]}")
        if notes := build_notes(build, commits):
            meta["notes"] = notes
            for note in notes:
                say(f"note: {note}")
        (run_dir / RUN_META).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        scratch = run_dir / "tmp"
        scratch.mkdir(exist_ok=True)
        with (run_dir / RECORDS).open("a", encoding="utf-8") as out:
            cells = [(v, i, s) for v in m.variants for i in m.inputs for s in m.settings()]
            for v, item, setting in cells:
                for r in range(1, m.repeats + 1):
                    if stopped():
                        state = "stopped"
                        raise _Stop
                    rec = run_cell(m, v, item, r, roots[v.name], scratch, setting)
                    out.write(json.dumps(rec) + "\n")
                    out.flush()
                    counts["runs"] += 1
                    counts["failed"] += not rec["ok"]
                    say(
                        f"{v.name} {row_of(item.name, setting)} #{r}: "
                        f"{'ok' if rec['ok'] else 'FAILED'} {rec['seconds']:.2f}s"
                    )
        shutil.rmtree(scratch, ignore_errors=True)
    except _Stop:
        say("stopped")
    except (RunError, MatrixError, OSError) as exc:
        state = "failed"
        counts["error"] = str(exc)
        say(f"failed: {exc}")
    finally:
        if not keep_roots and "m" in locals():
            for root in roots.values():
                remove_root(m, root)
            shutil.rmtree(run_dir / ROOTS, ignore_errors=True)
    result = {"state": state, "ended": now(), **counts}
    (run_dir / FINISHED).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    log.close()
    return result


class _Stop(Exception):
    pass


def run_matrix(run_dir: Path) -> Matrix:
    """The matrix a run was started with."""
    return _run_matrix(run_dir, json.loads((run_dir / RUN_META).read_text(encoding="utf-8")))


def command(run_dir: Path) -> list[str]:
    """The command that runs a prepared run (``run_variants`` with when=later)."""
    return [sys.executable, "-m", "graphkit_core.variants.runner", str(run_dir)]


def _run_matrix(run_dir: Path, meta: dict[str, Any]) -> Matrix:
    """The run's copy of the matrix: its patches are the copies beside it (what was started is
    what runs), its inputs and ``{matrix_dir}`` the original matrix's directory."""
    copy = run_dir / "matrix.toml"
    data = tomllib.loads(copy.read_text(encoding="utf-8"))
    for v in data.get("variants", []):
        if isinstance(v, dict) and "patch" in v:
            v["patch"] = str((run_dir / v["patch"]).resolve())
        elif isinstance(v, dict) and "changes" in v:  # the diff kept when it was started
            v.pop("changes")
            v.pop("from", None)
            v["patch"] = str((run_dir / CHANGES / f"{v['name']}.diff").resolve())
    return matrix_from_dict(data, Path(meta["matrix_file"]))


# ---- starting, watching, stopping --------------------------------------------------------


def start(m: Matrix, work_item: str, runs_dir: Path | None = None) -> Path:
    """Start a run in its own process; returns its directory at once."""
    d = new_run(m, work_item, runs_dir)
    with (d / LOG).open("a", encoding="utf-8") as log:
        proc = subprocess.Popen(
            command(d),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (d / PID).write_text(str(proc.pid), encoding="utf-8")  # the runner writes it too
    return d


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a finished child of this process is a zombie until reaped
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def info(run_dir: Path) -> RunInfo:
    meta = json.loads((run_dir / RUN_META).read_text(encoding="utf-8"))
    recs = run_dir / RECORDS
    n = sum(1 for _ in recs.open(encoding="utf-8")) if recs.exists() else 0
    fin = run_dir / FINISHED
    finished = json.loads(fin.read_text(encoding="utf-8")) if fin.exists() else {}
    if finished:
        state = finished.get("state", "finished")
    else:
        pid_file = run_dir / PID
        pid = int(pid_file.read_text()) if pid_file.exists() else 0
        if pid:
            state = "running" if _alive(pid) else "abandoned"
        else:
            state = "prepared"
    return RunInfo(run_dir.name, run_dir, meta, n, int(meta.get("runs", 0)), state, finished)


def runs(work_item: str, matrix: str = "", runs_dir: Path | None = None) -> list[RunInfo]:
    """A work item's runs (of one matrix if named), newest first."""
    base = (runs_dir or default_runs_dir()) / work_item
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.iterdir(), reverse=True):
        if (d / RUN_META).is_file() and (not matrix or d.name.startswith(f"{matrix}-")):
            try:
                out.append(info(d))
            except (OSError, ValueError):
                continue
    return out


def find_run(work_item: str, run_id: str, runs_dir: Path | None = None) -> Path:
    if not _RUN_ID.match(run_id) and not re.match(r"^[a-z0-9-]+-\d{8}-\d{6}-\d+$", run_id):
        raise RunError(f"not a run id: {run_id!r}")
    d = (runs_dir or default_runs_dir()) / work_item / run_id
    if not (d / RUN_META).is_file():
        raise RunError(f"no run {run_id!r} for work item {work_item}")
    return d


def stop(run_dir: Path) -> bool:
    """Ask a running run to stop after the cell in progress (the runner gets SIGTERM); False if
    it was not running."""
    pid_file = run_dir / PID
    if (run_dir / FINISHED).exists() or not pid_file.exists():
        return False
    pid = int(pid_file.read_text())
    if not _alive(pid):
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return False
    return True


def records(run_dir: Path) -> list[dict[str, Any]]:
    path = run_dir / RECORDS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def history(work_item: str, matrix: str, runs_dir: Path | None = None) -> list[dict[str, Any]]:
    """Every record of a matrix's earlier runs, for estimates."""
    out: list[dict[str, Any]] = []
    for r in runs(work_item, matrix, runs_dir):
        out.extend(records(r.path))
    return out


def main(argv_: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv_ is None else argv_)
    keep = "--keep-roots" in args
    args = [a for a in args if a != "--keep-roots"]
    if len(args) != 1:
        print("usage: python -m graphkit_core.variants.runner <run dir> [--keep-roots]")
        return 2
    run_dir = Path(args[0])
    (run_dir / PID).write_text(str(os.getpid()), encoding="utf-8")
    flag = {"stop": False}

    def on_term(_sig: int, _frame: Any) -> None:
        flag["stop"] = True

    signal.signal(signal.SIGTERM, on_term)
    result = execute(run_dir, keep_roots=keep, stopped=lambda: flag["stop"])
    return 0 if result["state"] == "finished" else 1


if __name__ == "__main__":
    raise SystemExit(main())
