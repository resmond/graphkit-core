"""Throwaway repositories, with a bare one beside them as the remote. No network, and nobody's own
git settings: they are switched off here."""

import os
import subprocess

import pytest

from graphkit_core.explorer.git import Git
from graphkit_core.explorer.read import read_status

WHO = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


@pytest.fixture(autouse=True)
def plain_git(tmp_path, monkeypatch):
    for key, value in WHO.items():
        monkeypatch.setenv(key, value)
    for key in ("GIT_SSH_COMMAND", "GIT_DIR", "EMAIL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


class Repo:
    """Plain git, to make a state and to check a result: never our own reader."""

    def __init__(self, root, *init):
        self.root = root
        self.path = os.path.realpath(root)
        root.mkdir(parents=True, exist_ok=True)
        self.run("init", "-q", "-b", "main", *init)
        self.run("config", "user.name", "Ada")
        self.run("config", "user.email", "ada@example.org")

    def raw(self, *args, check=True, **more):
        done = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, **more)
        assert not check or done.returncode == 0, done.stderr
        return done

    def run(self, *args):
        return os.fsdecode(self.raw(*args).stdout).strip()

    def write(self, **files):
        for name, text in files.items():
            self.put(name, text)

    def put(self, name, data):
        path = os.path.join(os.fsencode(str(self.root)), os.fsencode(name))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())

    def commit(self, message="x", files=None):
        for name, data in (files or {}).items():
            self.put(name, data)
        self.run("add", "-A")
        self.run("commit", "-qm", message, "--allow-empty")
        return self.run("rev-parse", "HEAD")

    def hook(self, name, text):
        path = self.root / ".git" / "hooks" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("#!/bin/sh\n" + text)
        path.chmod(0o755)

    @property
    def git(self):
        return Git(self.path)

    def status(self):
        return read_status(self.git)


@pytest.fixture
def make(tmp_path):
    return lambda name="repo", *init: Repo(tmp_path / name, *init)


@pytest.fixture
def repo(make):
    r = make()
    r.commit("first", {"a.txt": "one\ntwo\nthree\n"})
    return r


@pytest.fixture
def remote(tmp_path, repo):
    """``repo`` with a bare repository as its origin, everything pushed."""
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    repo.run("remote", "add", "origin", str(bare))
    repo.run("push", "-q", "-u", "origin", "main")
    return bare


@pytest.fixture
def other(tmp_path, remote):
    """Someone else's clone of the same remote."""
    clone = Repo(tmp_path / "other")
    clone.run("remote", "add", "origin", str(remote))
    clone.run("fetch", "-q")
    clone.run("reset", "-q", "--hard", "origin/main")
    clone.run("branch", "-q", "-u", "origin/main")
    return clone
