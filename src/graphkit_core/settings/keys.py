"""API keys in the user's own keyring (no Qt): KDE Wallet or GNOME Keyring through the Secret
Service, the macOS Keychain, the Windows Credential Manager (the ``keyring`` package).

Each user stores their own keys; none are written to a file. Entries are under the service
``qt-graphkit-app``: ``anthropic-api-key`` for Claude and ``llm:<name>`` for a local model server.
"""

from __future__ import annotations

import keyring
import keyring.errors
from keyring.backends import fail, null

SERVICE = "qt-graphkit-app"
CLAUDE = "anthropic-api-key"


class KeyStoreError(RuntimeError):
    pass


def llm_key(name: str) -> str:
    return f"llm:{name}"


def store_name() -> str | None:
    """The keyring in use (e.g. "SecretService Keyring"), or None when there is none."""
    backend = keyring.get_keyring()
    if isinstance(backend, (fail.Keyring, null.Keyring)):
        return None
    return getattr(backend, "name", type(backend).__name__)


def get_key(entry: str) -> str | None:
    try:
        return keyring.get_password(SERVICE, entry) or None
    except keyring.errors.KeyringError as exc:
        raise KeyStoreError(f"keyring: {exc}") from None


def set_key(entry: str, value: str) -> None:
    if store_name() is None:
        raise KeyStoreError("no keyring on this system to keep the key in")
    try:
        keyring.set_password(SERVICE, entry, value)
    except keyring.errors.KeyringError as exc:
        raise KeyStoreError(f"keyring: {exc}") from None


def delete_key(entry: str) -> None:
    try:
        keyring.delete_password(SERVICE, entry)
    except keyring.errors.PasswordDeleteError:
        pass  # nothing stored
    except keyring.errors.KeyringError as exc:
        raise KeyStoreError(f"keyring: {exc}") from None
