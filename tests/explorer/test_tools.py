import json
import os

import pytest

from graphkit_core.explorer.git import Git, GitError
from graphkit_core.explorer.roots import Roots
from graphkit_core.explorer.state import Explorer
from graphkit_core.explorer.tools import GROUP, explorer_tools, is_secret
from graphkit_core.tool_profiles import CLAUDE, LOCAL, available
from graphkit_core.tools import Later, start_handler

READS = {"explorer_repos", "repo_status", "repo_files", "repo_file", "repo_diff", "repo_commits",
         "repo_branches"}  # fmt: skip
WRITES = {"repo_stage", "repo_unstage", "repo_commit", "repo_switch"}


class Host:
    """Runs git at once, or when ``go`` is called."""

    def __init__(self, *paths, wait=False):
        roots = Roots()
        for p in paths:
            roots = roots.add(str(p))
        self.explorer, self.root, self.wait, self.jobs = Explorer(roots), None, wait, []

    def tools_root(self):
        return self.root or self.explorer.active

    def read(self, root, job):
        later = Later("asked")

        def run():
            try:
                later.resolve(job(Git(root)))
            except (GitError, ValueError) as exc:
                later.resolve(str(exc), True)

        self.jobs.append(run) if self.wait else run()
        return later

    def write(self, root, what, job):
        return self.read(root, job)

    def call(self, name, **args):
        spec = next(s for s in explorer_tools(self) if s.name == name)
        out = start_handler(spec, args)
        if isinstance(out, Later):
            return out
        return (out.is_error, out.content if out.is_error else json.loads(out.content))


@pytest.fixture
def host(repo):
    return Host(repo.root)


def test_the_tools_there_are_and_the_ones_there_are_not(host):
    specs = {s.name: s for s in explorer_tools(host)}
    assert set(specs) == READS | WRITES and all(s.group == GROUP for s in specs.values())
    for word in ("push", "fetch", "pull", "add_root", "remove"):
        assert not any(word in name for name in specs)
    for name, s in specs.items():
        assert (s.needs_approval, s.side_effect) == (
            (True, "write") if name in WRITES else (False, "read")
        )
        assert available(s, CLAUDE) and not available(s, LOCAL)
        assert available(s, CLAUDE, explore=True) == (name in READS)
        if name in WRITES:
            assert "repo" in s.schema["required"] and "changes the repository" in s.description


def test_reading(host, repo):
    head = repo.run("rev-parse", "HEAD")
    repo.write(**{"a.txt": "one\n2\nthree\n", "n.txt": "n"})
    _, out = host.call("repo_status")
    assert out["repository"] == "repo" and out["branch"] == "main"
    assert out["not_staged"]["files"][0] == {"path": "a.txt", "change": "modified"}
    assert host.call("repo_files", text="N.T")[1]["files"] == ["n.txt"]
    assert host.call("repo_file", path="a.txt", first=2, last=2)[1]["text"] == "2"
    assert host.call("repo_file", path="a.txt", commit="HEAD")[1]["text"] == "one\ntwo\nthree"
    assert "-two\n+2" in host.call("repo_diff", path="a.txt")[1]["difference"]
    assert host.call("repo_diff", path="a.txt", which="staged")[1]["difference"] == "none"
    out = host.call("repo_diff", path="a.txt", which="commit", commit=head)[1]
    assert out["which"] == f"commit {head[:7]}" and "+one" in out["difference"]
    assert host.call("repo_commits")[1]["commits"][0]["id"] == head
    assert host.call("repo_branches")[1]["branches"][0]["name"] == "main"
    assert host.call("explorer_repos")[1]["repositories"][0]["active"] is True


def test_what_is_not_read(host, repo, tmp_path):
    (tmp_path / "outside.txt").write_text("TOP")
    (tmp_path / "outdir").mkdir()
    (tmp_path / "outdir" / "f.txt").write_text("TOP")
    repo.commit("c", {".env": "TOP", "sub/.ENV.local": "TOP", "server.key": "TOP"})
    repo.write(**{".gitignore": "*.log\nhidden/\n", "x.log": "TOP", "hidden/f.txt": "TOP"})
    os.symlink(tmp_path / "outside.txt", repo.root / "link")
    os.symlink(tmp_path / "outdir", repo.root / "dirlink")
    os.symlink(".env", repo.root / "innocent.txt")
    os.symlink("x.log", repo.root / "innocent2.txt")
    os.symlink("hidden", repo.root / "innocent3")
    bad = [
        ".env", "sub/.ENV.local", "server.key", "x.log", "hidden/f.txt", "../outside.txt",
        str(tmp_path / "outside.txt"), "link", "dirlink/f.txt", "innocent.txt", "innocent2.txt",
        "innocent3/f.txt", ".git/config", "a/../../outside.txt", "", ".", "sub/../.env",
    ]  # fmt: skip
    for path in bad:
        for name, more in (
            ("repo_file", {}),
            ("repo_file", {"commit": "HEAD"}),
            ("repo_diff", {}),
            ("repo_diff", {"which": "commit", "commit": "HEAD"}),
        ):
            error, out = host.call(name, path=path, **more)
            assert error and "TOP" not in out, (name, path, out)
    assert "is ignored by git" in host.call("repo_file", path="x.log")[1]
    assert "is ignored by git" in host.call("repo_file", path="innocent2.txt")[1]
    assert "leads outside" in host.call("repo_file", path="dirlink/f.txt")[1]
    repo.write(**{":(top)x": "odd", "[1].txt": "odd"})
    assert host.call("repo_file", path=":(top)x")[1]["text"] == "odd"
    assert host.call("repo_file", path="[1].txt")[1]["text"] == "odd"
    assert ".env" in host.call("repo_files")[1]["files"]  # its name may be listed
    assert not host.call("repo_file", path="a.txt")[0]


def test_a_rename_of_a_secret_is_not_shown(host, repo):
    repo.commit("c", {".env": "TOP\n" * 20})
    repo.run("mv", ".env", "plain.txt")
    error, out = host.call("repo_diff", path="plain.txt", which="staged")
    assert error and "TOP" not in out


def test_secret_names():
    for name in (".env", ".env.prod", "secrets.yaml", "credentials", "x/Credentials.json", "a.pem",
                 "b.KEY", "id_rsa", "id_ed25519.pub"):  # fmt: skip
        assert is_secret(name), name
    assert not any(map(is_secret, ("environment.py", "my_secrets.py", "keys.py", ".envrc")))


def test_writing_names_its_repository(host, repo):
    repo.write(**{"a.txt": "1", "b.txt": "b"})
    assert host.call("repo_stage", files=["a.txt"])[0]
    assert not host.call("repo_stage", repo="repo", files=["a.txt"])[0]
    assert host.call("repo_commit", repo="repo", message="m", files=["a.txt", "b.txt"])[0]
    error, out = host.call("repo_commit", repo="repo", message="m", files=["a.txt"])
    assert not error and out["commit"] == repo.run("rev-parse", "HEAD")
    assert not host.call("repo_switch", repo="repo", branch="new", create=True)[0]
    assert repo.run("branch", "--show-current") == "new"
    assert host.call("repo_stage", repo="other", files=["b.txt"])[0]
    assert host.call("repo_stage", repo="repo", files=["."])[0]
    assert repo.run("status", "--porcelain") == "?? b.txt"


def test_the_repository_is_settled_when_the_call_arrives(repo, make):
    other = make("other")
    other.commit("o", {"o.txt": "o"})
    host = Host(repo.root, other.root, wait=True)
    later = host.call("repo_files")
    host.explorer.do("card", other.path)
    host.jobs[0]()
    got = []
    later.then(lambda outcome, _error: got.append(json.loads(outcome.content)))
    assert got[0]["repository"] == "repo" and got[0]["files"] == ["a.txt"]


def test_no_list_and_a_repository_that_left(repo):
    assert "lists no repository" in Host().call("repo_status")[1]
    host = Host(repo.root)
    host.root = "/gone"
    assert "not in the Explorer any more" in host.call("repo_status")[1]


def test_a_plain_folder(tmp_path):
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "f.txt").write_text("f\n")
    (tmp_path / "plain" / ".env").write_text("TOP")
    host = Host(tmp_path / "plain")
    assert host.call("repo_file", path="f.txt")[1]["text"] == "f"
    assert host.call("repo_file", path=".env")[0] and host.call("repo_status")[0]
    assert sorted(host.call("repo_files")[1]["files"]) == [".env", "f.txt"]
