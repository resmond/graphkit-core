"""Who may publish: a person's authorities, from a local roles file (no login).

    # ~/.config/<app>/roles.toml
    person = "the person at this desk"
    authorities = ["publisher"]

A missing file holds no authorities. The file is read when asked (``load_roles`` at each check),
so a change counts at the next publish.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

PUBLISHER = "publisher"


@dataclass(frozen=True)
class Roles:
    person: str = "the person at this desk"
    authorities: tuple[str, ...] = ()


def roles_path(app: str) -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / app / "roles.toml"


def load_roles(path: str | Path) -> Roles:
    path = Path(path)
    if not path.exists():
        return Roles()
    try:
        raw = tomllib.loads(path.read_text())
    except (tomllib.TOMLDecodeError, OSError):
        return Roles()  # an unreadable file grants nothing
    person = str(raw.get("person") or Roles.person)
    held = raw.get("authorities") or ()
    return Roles(person, tuple(str(a) for a in held) if isinstance(held, list) else ())


def allows(
    roles: Roles, authority: str = PUBLISHER, where: str = "the roles file"
) -> tuple[bool, str]:
    """Whether ``roles`` hold ``authority``, and why, in plain words."""
    if authority in roles.authorities:
        return True, f"{roles.person} holds {authority} ({where})"
    return False, f"{roles.person} does not hold {authority}: {where} grants it, under authorities"
