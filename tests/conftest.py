import subprocess

import keyring
import keyring.backend
import keyring.errors
import pytest


@pytest.fixture(autouse=True)
def no_user_files(tmp_path, monkeypatch):
    """Tests never read or write the developer's own config, settings, state or cache."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("QT_GRAPHKIT_APP_CONFIG", str(tmp_path / "none.toml"))
    monkeypatch.setenv("QT_GRAPHKIT_APP_SETTINGS", str(tmp_path / "settings.toml"))
    monkeypatch.setenv("QT_GRAPHKIT_APP_STATE", str(tmp_path / "state.json"))


class MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.entries.get((service, username))

    def set_password(self, service, username, password):
        self.entries[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.entries:
            raise keyring.errors.PasswordDeleteError(username)
        del self.entries[(service, username)]


@pytest.fixture(autouse=True)
def memory_keyring():
    """Tests never read or write the developer's own keyring (nor look for it on D-Bus)."""
    ring = MemoryKeyring()
    keyring.set_keyring(ring)
    return ring


class Repo:
    """A small repository of its own."""

    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.git("init", "-q")

    def git(self, *args):
        who = ("-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false")
        done = subprocess.run(["git", "-C", str(self.root), *who, *args], capture_output=True)
        assert done.returncode == 0, done.stderr
        return done.stdout.decode().strip()

    def commit(self, **files):
        for name, data in files.items():
            path = self.root / name
            if data is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD")

    def change(self, base, head):
        from graphkit_core.exhibit.change import read_change
        from graphkit_core.node_text import Git

        return read_change(Git(self.root), base, head)


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "repo")
