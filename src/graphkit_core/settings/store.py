"""Per-user settings the Settings dialog writes and the window reads at start-up (no Qt).

One file per user: ``$QT_GRAPHKIT_APP_SETTINGS``, else
``$XDG_CONFIG_HOME/qt-graphkit-app/settings.toml`` (``~/.config/...``). The app writes it; it
holds choices, never keys (``settings.keys`` keeps those in the user's keyring)::

    start_chat = "claude"             # the chat at start: "claude", "llm:<name>" or "echo"
    author = "Ada Lovelace"           # your name, written in the work item versions you save
    theme = "light"                   # or "dark"
    work_items_dir = ""               # default: .work-items/ at the repository root (see below)
    shared_parts_dir = ""             # the job builder's shared parts (codegraph's), if any
    editor_link = false               # open the editor link (VS Code, scripts) at start
    classic_panels = false            # show the Work items and Chat panels at start
    message_size = "compact"          # the graph's message box: compact, normal, large
    panel_text = 140                  # the panels' text size, percent of the desktop's
    speech_rate = 0                   # how fast callouts are read aloud, -100 to 100
    properties_floating = true        # properties as a card over the graph (false: a panel)
    properties_opacity = 1.0          # the card's opacity, 0.2 to 1.0

    [claude]
    model = "claude-opus-5-5"
    effort = "medium"                 # low, medium, high, xhigh, max
    max_tokens = 64000

    [llm.flash]                       # local model servers: the keys of local_llm.LocalLLMConfig
    url = "http://127.0.0.1:8080/v1"
    ssh_tunnel = "user@gpu-box.local"

The hand-written ``sources.toml`` may list ``[llm.<name>]`` tables too; a name may be in only one
of the two files.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomli_w

from graphkit_core.local_llm import LLMConfigError, LocalLLMConfig
from graphkit_core.talk.speech import RATES

THEMES = ("light", "dark")
CLAUDE_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MESSAGE_SIZES = ("compact", "normal", "large")
MIN_OPACITY = 0.2
PANEL_TEXT = (80, 250)  # percent


class SettingsError(ValueError):
    pass


def settings_path() -> Path:
    env = os.environ.get("QT_GRAPHKIT_APP_SETTINGS")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "qt-graphkit-app" / "settings.toml"


@dataclass(frozen=True)
class ClaudeSettings:
    model: str = CLAUDE_MODELS[0]
    effort: str = "medium"
    max_tokens: int = 64000


@dataclass(frozen=True)
class Settings:
    claude: ClaudeSettings = ClaudeSettings()
    start_chat: str = "claude"
    llms: dict[str, LocalLLMConfig] = field(default_factory=dict)
    author: str = ""
    work_items_dir: str = ""  # empty: found from the repository root (work_items.find_directory)
    theme: str = "light"
    shared_parts_dir: str = ""  # empty: no shared parts on the job builder's search path
    editor_link: bool = False  # open the editor link (D18) at start
    classic_panels: bool = False  # show the Work items and Chat panels at start (VS Code has them)
    message_size: str = "compact"  # the graph's message box (D27)
    properties_floating: bool = True  # properties over the graph; False: docked beside it
    properties_opacity: float = 1.0  # the floating card's opacity
    panel_text: int = 140  # the panels' text size, percent of the desktop's font
    speech_rate: int = 0  # how fast callouts are read aloud; 0: the voice's own speed (D40)

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> Settings:
        unknown = sorted(
            set(data)
            - {
                "start_chat",
                "claude",
                "llm",
                "author",
                "work_items_dir",
                "theme",
                "shared_parts_dir",
                "editor_link",
                "classic_panels",
                "message_size",
                "properties_floating",
                "properties_opacity",
                "panel_text",
                "speech_rate",
            }
        )
        if unknown:
            raise SettingsError(f"unknown settings {unknown}")
        claude = dict(data.get("claude", {}))
        bad = sorted(set(claude) - {"model", "effort", "max_tokens"})
        if bad:
            raise SettingsError(f"[claude]: unknown keys {bad}")
        theme = data.get("theme", "light")
        if theme not in THEMES:
            raise SettingsError(f"theme is one of {', '.join(THEMES)}")
        effort = claude.get("effort", "medium")
        if effort not in EFFORTS:
            raise SettingsError(f"[claude]: effort is one of {', '.join(EFFORTS)}")
        max_tokens = claude.get("max_tokens", 64000)
        if not isinstance(max_tokens, int) or max_tokens < 1:
            raise SettingsError("[claude]: max_tokens is a positive whole number")
        editor_link = data.get("editor_link", False)
        if not isinstance(editor_link, bool):
            raise SettingsError("editor_link is true or false")
        classic_panels = data.get("classic_panels", False)
        if not isinstance(classic_panels, bool):
            raise SettingsError("classic_panels is true or false")
        message_size = data.get("message_size", "compact")
        if message_size not in MESSAGE_SIZES:
            raise SettingsError(f"message_size is one of {', '.join(MESSAGE_SIZES)}")
        floating = data.get("properties_floating", True)
        if not isinstance(floating, bool):
            raise SettingsError("properties_floating is true or false")
        opacity = data.get("properties_opacity", 1.0)
        if (
            isinstance(opacity, bool)
            or not isinstance(opacity, int | float)
            or not MIN_OPACITY <= opacity <= 1.0
        ):
            raise SettingsError(f"properties_opacity is a number from {MIN_OPACITY} to 1.0")
        panel_text = data.get("panel_text", 140)
        low, high = PANEL_TEXT
        if type(panel_text) is not int or not low <= panel_text <= high:
            raise SettingsError(f"panel_text is a whole number from {low} to {high} (percent)")
        speech_rate = data.get("speech_rate", 0)
        if type(speech_rate) is not int or not RATES[0] <= speech_rate <= RATES[1]:
            raise SettingsError(f"speech_rate is a whole number from {RATES[0]} to {RATES[1]}")
        try:
            llms = {
                name: LocalLLMConfig.from_mapping(name, cfg)
                for name, cfg in data.get("llm", {}).items()
            }
        except LLMConfigError as exc:
            raise SettingsError(str(exc)) from None
        return cls(
            ClaudeSettings(str(claude.get("model", CLAUDE_MODELS[0])), effort, max_tokens),
            str(data.get("start_chat", "claude")),
            llms,
            str(data.get("author", "")),
            str(data.get("work_items_dir", "")),
            theme,
            str(data.get("shared_parts_dir", "")),
            editor_link,
            classic_panels,
            message_size=message_size,
            properties_floating=floating,
            properties_opacity=float(opacity),
            panel_text=panel_text,
            speech_rate=speech_rate,
        )

    def to_mapping(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "start_chat": self.start_chat,
            "author": self.author,
            "work_items_dir": self.work_items_dir,
            "theme": self.theme,
            "shared_parts_dir": self.shared_parts_dir,
            "editor_link": self.editor_link,
            "classic_panels": self.classic_panels,
            "message_size": self.message_size,
            "properties_floating": self.properties_floating,
            "properties_opacity": self.properties_opacity,
            "panel_text": self.panel_text,
            "claude": {
                "model": self.claude.model,
                "effort": self.claude.effort,
                "max_tokens": self.claude.max_tokens,
            },
        }
        if self.speech_rate:  # left out at its default: an older app refuses keys it lacks
            data["speech_rate"] = self.speech_rate
        if self.llms:
            data["llm"] = {name: cfg.to_mapping() for name, cfg in self.llms.items()}
        return data


def load_settings(path: Path | None = None) -> Settings:
    """The user's settings, or the defaults when there is no file yet."""
    path = path or settings_path()
    if not path.exists():
        return Settings()
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError(f"{path}: {exc}") from None
    try:
        return Settings.from_mapping(data)
    except SettingsError as exc:
        raise SettingsError(f"{path}: {exc}") from None


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    """Write the settings (readable by the user only), replacing the file in one step."""
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".toml.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(b"# qt-graphkit-app settings, written by Chat > Settings. No keys here.\n")
        tomli_w.dump(settings.to_mapping(), f)
    os.replace(tmp, path)
    return path
