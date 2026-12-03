import pytest


@pytest.fixture(autouse=True)
def no_user_cache(tmp_path, monkeypatch):
    """Tests never write the developer's own cache (the viewer keeps pages there)."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
