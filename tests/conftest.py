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
