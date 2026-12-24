"""Running git: the environment, every command line the Explorer can use, and git's refusals sorted
into the cases a person can do something about (brief, sections 11 and 12).

``Git(root)`` runs a ``Command`` in that folder and waits for it, so a host calls it on a thread of
its own. Nothing here asks which repository is active: each call names its folder.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

READ, NETWORK, COMMIT, TREE = "read", "network", "commit", "tree"  # what a command does
LIMITS: dict[str, float | None] = {READ: 30, NETWORK: 120, COMMIT: 900, TREE: None}
STOPPABLE = frozenset({READ, NETWORK})  # what closing the app may end
MAX_OUT = 64_000_000  # bytes of any answer

# ---- what git refused, sorted ----------------------------------------------------------------
GONE, NOT_REPO, NO_GIT, OWNER = "gone", "not-a-repository", "no-git", "owner"
LOCK, HOOK, IDENTITY, SIGN_IN = "lock", "hook", "identity", "sign-in"
REJECTED, OVERWRITE, NO_UPSTREAM, DIVERGED = "rejected", "overwrite", "upstream-gone", "diverged"
CHANGED, TIMEOUT, STOPPED, TOO_LARGE, NAME, OTHER = (
    "changed", "timeout", "stopped", "too-large", "name", "other",
)  # fmt: skip

WORDS = {
    GONE: "Folder not found",
    NOT_REPO: "This folder is not a git repository.",
    NO_GIT: "The git command was not found, so repositories are shown as plain folders.",
    OWNER: "Git does not read this folder, because it belongs to someone else.",
    LOCK: "Another git command is working in this repository. Try again in a moment.",
    HOOK: "The commit was refused by a hook.",
    IDENTITY: "Git does not know your name yet",
    SIGN_IN: (
        "The remote asked for a sign-in, which this panel cannot answer. Do it once in a terminal."
    ),
    REJECTED: "The remote has commits you do not have. Fetch, then pull.",
    CHANGED: "The staged files changed since they were shown. Look again, then commit.",
    STOPPED: "Stopped.",
    TOO_LARGE: "Too large to show here",
}


@dataclass(frozen=True)
class Refusal:
    kind: str
    text: str  # for the person
    details: str = ""  # git's own words
    files: tuple[str, ...] = ()


class GitError(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.text)
        self.refusal = refusal


def refuse(kind: str, text: str = "", details: str = "", files: Sequence[str] = ()) -> GitError:
    return GitError(Refusal(kind, text or WORDS[kind], details, tuple(files)))


# ---- the command lines ------------------------------------------------------------------------
@dataclass(frozen=True)
class Command:
    args: tuple[str, ...]
    kind: str = READ
    stdin: bytes = b""
    literal: bool = True  # names are names, never patterns

    @property
    def limit(self) -> float | None:
        return LIMITS[self.kind]


_FILES = ("--pathspec-from-file=-", "--pathspec-file-nul")


def _names(paths: Sequence[str]) -> bytes:
    if not paths:
        raise ValueError("no files named: git would take all of them")
    return b"\0".join(os.fsencode(p) for p in paths)


def read(*args: str) -> Command:
    return Command(("--no-optional-locks", *args))


def ignored(path: str) -> Command:
    """Answers 0 for an ignored path, 1 for another. It refuses to run with literal names, so the
    path begins with ``./``, which leaves nothing in it to be read as a pattern's sign."""
    return Command(("--no-optional-locks", "check-ignore", "-q", "--", f"./{path}"), literal=False)


def status() -> Command:
    return read("status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all")


def stage(paths: Sequence[str]) -> Command:
    return Command(("add", "-A", *_FILES), TREE, _names(paths))


def unstage(paths: Sequence[str]) -> Command:
    return Command(("reset", "-q", *_FILES), TREE, _names(paths))


def commit(message: str) -> Command:
    return Command(
        ("commit", "--cleanup=whitespace", "-F", "-"),
        COMMIT,
        message.encode("utf-8", "surrogateescape"),
    )


def check_name(name: str) -> Command:
    return read("check-ref-format", "--branch", name)


def switch(name: str) -> Command:
    return Command(("switch", "--no-guess", name), TREE)


def create(name: str) -> Command:
    return Command(("switch", "-c", name), TREE)


def fetch(remote: str) -> Command:
    return Command(("fetch", remote), NETWORK)


def forward() -> Command:
    """The fast-forward. A person's ``merge.autoStash`` would stash, which this never does."""
    return Command(("-c", "merge.autoStash=false", "merge", "--ff-only", "@{upstream}"), TREE)


def push(remote: str, commit_id: str, branch: str) -> Command:
    """Exactly this commit to that branch: no tags and no submodules, whatever the settings say."""
    only = ("-c", "push.followTags=false", "-c", "push.recurseSubmodules=no")
    where = f"{commit_id}:refs/heads/{branch}"
    return Command((*only, "push", "--porcelain", remote, where), NETWORK)


def set_upstream(remote: str, remote_branch: str, branch: str) -> Command:
    return Command(("branch", f"--set-upstream-to={remote}/{remote_branch}", branch), TREE)


# ---- running them -----------------------------------------------------------------------------
_DROPPED = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_NAMESPACE", "GIT_PREFIX",
)  # fmt: skip
_SET = {
    "LC_ALL": "C.UTF-8",
    "LANGUAGE": "en",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "/bin/false",
    "SSH_ASKPASS_REQUIRE": "never",
    "GIT_LITERAL_PATHSPECS": "1",
}


def environment(base: Mapping[str, str], own_ssh: bool) -> dict[str, str]:
    """``base`` for git: nothing in it names a repository, and nothing may ask for a password.
    ``own_ssh``: the person has set how ssh is started (``core.sshCommand``)."""
    env = {k: v for k, v in base.items() if k not in _DROPPED} | _SET
    if not own_ssh and "GIT_SSH_COMMAND" not in base:
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    return env


@dataclass(frozen=True)
class Answer:
    code: int
    out: bytes
    err: str


class Stopper:
    """Ends what may be ended when the host closes; a commit or a switch goes on by itself."""

    def __init__(self) -> None:
        self._running: set[subprocess.Popen] = set()
        self._lock = threading.Lock()
        self.stopped = False

    def add(self, process: subprocess.Popen) -> None:
        with self._lock:
            self._running.add(process)
        if self.stopped:
            kill(process)

    def discard(self, process: subprocess.Popen) -> None:
        with self._lock:
            self._running.discard(process)

    def stop(self) -> None:
        self.stopped = True
        with self._lock:
            some = list(self._running)
        for process in some:
            kill(process)


def kill(process: subprocess.Popen) -> None:
    """A process and what it started (ssh)."""
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            process.kill()


class Git:
    """git in one folder. ``program``: another git (tests)."""

    def __init__(self, root: str, stopper: Stopper | None = None, program: str = "git") -> None:
        self.root = str(root)
        self.stopper = stopper or Stopper()
        self.program = program

    def run(self, command: Command, most: int = MAX_OUT) -> Answer:
        """What git answered, whatever it was; GitError when it could not be asked, took too long
        or said more than ``most`` bytes."""
        own_ssh = command.kind == NETWORK and bool(
            self.run(read("config", "--get", "core.sshCommand")).out.strip()
        )
        if self.stopper.stopped and command.kind in STOPPABLE:
            raise refuse(STOPPED)
        args = [self.program, "-C", self.root, *command.args]
        # files, not pipes: a commit that outlives the app must not end at a closed pipe
        with (
            tempfile.TemporaryFile() as stdin,
            tempfile.TemporaryFile() as err,
            tempfile.TemporaryFile() as out,
        ):
            stdin.write(command.stdin)
            stdin.seek(0)
            piped = command.kind == READ
            env = environment(os.environ, own_ssh)
            if not command.literal:
                env.pop("GIT_LITERAL_PATHSPECS")
            try:
                process = subprocess.Popen(
                    args,
                    stdin=stdin,
                    stdout=subprocess.PIPE if piped else out,
                    stderr=err,
                    env=env,
                    start_new_session=True,
                )
            except FileNotFoundError:
                raise refuse(NO_GIT) from None
            except OSError as exc:
                raise refuse(OTHER, "Git could not be started.", str(exc)) from None
            late = threading.Event()
            timer = None
            if command.limit is not None:

                def stop() -> None:
                    late.set()
                    kill(process)

                timer = threading.Timer(command.limit, stop)
                timer.daemon = True
                timer.start()
            if command.kind in STOPPABLE:
                self.stopper.add(process)
            data, large = b"", False
            try:
                if piped:
                    with process.stdout:
                        data = process.stdout.read(most + 1)
                        if large := len(data) > most:
                            kill(process)
                process.wait()
            finally:
                if timer is not None:
                    timer.cancel()
                self.stopper.discard(process)
            if large:
                raise refuse(TOO_LARGE)
            if not piped:
                out.seek(0)
                data = out.read(most)
            err.seek(0)
            said = err.read(200_000).decode("utf-8", "replace").strip()
        if late.is_set():
            what = f"Git was stopped after {command.limit:g} seconds without an answer."
            raise refuse(TIMEOUT, what, said)
        if process.returncode < 0 and self.stopper.stopped and command.kind in STOPPABLE:
            raise refuse(STOPPED)
        return Answer(process.returncode, data, said)

    def ask(self, *args: str, most: int = MAX_OUT) -> bytes:
        """A question's answer; GitError when git refuses."""
        answer = self.run(read(*args), most)
        if answer.code:
            raise GitError(sort(answer))
        return answer.out

    def said(self, *args: str) -> str | None:
        """An answer as one text without its line end; None when git refuses."""
        answer = self.run(read(*args))
        return None if answer.code else os.fsdecode(answer.out).removesuffix("\n")

    def do(self, command: Command) -> Answer:
        """A command that has to work; GitError when git refuses."""
        answer = self.run(command)
        if answer.code:
            raise GitError(sort(answer))
        return answer


# ---- sorting what git said --------------------------------------------------------------------
_PATTERNS = (
    (OWNER, r"detected dubious ownership"),
    (NOT_REPO, r"not a git repository|must be run in a work tree"),
    (GONE, r"cannot change to '.*': No such file"),
    (LOCK, r"\.lock': File exists|Another git process seems to be running"),
    (IDENTITY, r"Please tell me who you are|empty ident name|unable to auto-detect email"
               r"|no (?:name|email) was given"),
    (SIGN_IN, r"could not read (?:Username|Password)|Authentication failed"
              r"|terminal prompts disabled|Permission denied \(|Host key verification failed"
              r"|unable to read askpass|HTTP Basic: Access denied"),
)  # fmt: skip
_OVERWRITE = re.compile(
    r"^error: (?:Your local changes to the following files|The following untracked working tree "
    r"files) would be (?:overwritten|removed) by \w+:\n((?:\t.*\n?)+)",
    re.MULTILINE,
)


def sort(answer: Answer) -> Refusal:
    """Which case a refusal is; ``OTHER`` keeps git's last line as its text."""
    text = answer.err
    for kind, pattern in _PATTERNS:
        if re.search(pattern, text):
            return Refusal(kind, WORDS[kind], text)
    files = [f.strip("\t") for m in _OVERWRITE.finditer(text) for f in m[1].splitlines()]
    if files:
        return Refusal(OVERWRITE, _overwrite("This", files), text, tuple(files))
    lines = [x for x in text.splitlines() if x.strip()]
    main = next((x for x in lines if x.startswith(("fatal: ", "error: "))), "")
    first = main.partition(": ")[2] or (lines[-1] if lines else f"code {answer.code}")
    return Refusal(OTHER, f"Git refused: {first}", text)


def _overwrite(what: str, files: Sequence[str]) -> str:
    n = len(files)
    return f"{what} would overwrite changes in {n} file{'' if n == 1 else 's'}"


def overwriting(refusal: Refusal, what: str) -> Refusal:
    """The same with its first word: "Switching", "Pulling"."""
    if refusal.kind != OVERWRITE:
        return refusal
    return Refusal(OVERWRITE, _overwrite(what, refusal.files), refusal.details, refusal.files)
