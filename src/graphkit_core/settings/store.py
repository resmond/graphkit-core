"""Per-user settings the Settings dialog writes and the window reads at start-up (no Qt).

One file per user: ``$QT_GRAPHKIT_APP_SETTINGS``, else
``$XDG_CONFIG_HOME/qt-graphkit-app/settings.toml`` (``~/.config/...``). The app writes it; it
holds choices, never keys (``settings.keys`` keeps those in the user's keyring)::

    start_chat = "claude"             # the chat at start: "claude", "llm:<name>" or "echo"
    author = "Ada Lovelace"           # your name, written in the work item versions you save
    theme = "dark"                    # or "light"
    work_items_dir = ""               # default: .work-items/ at the repository root (see below)
    shared_parts_dir = ""             # the job builder's shared parts (codegraph's), if any
    editor_link = false               # open the editor link (VS Code, scripts) at start
    classic_panels = false            # show the Work items and Chat panels at start
    message_size = "compact"          # the graph's message box: compact, normal, large
    panel_text = 140                  # text around the graph, % of the desktop's (a layout first)
    speech_rate = 0                   # the first pace of Speaking, -100 to 100; the talk panel
                                      # has a slider since D42, and remembers it
    speech_delay = 0                  # ms until the loudspeaker is heard: a wireless one is late,
                                      # and what lights up with the voice waits for it; by hand
    properties_shown = false          # the selected node's properties are shown; false: the
                                      # panel stays away in both forms, until it is worked on again
    properties_floating = true        # properties as a card over the graph (false: a panel)
    make_room = false                 # panels give way to the one in focus (D43)
    make_room_movement = true         # and are seen moving
    change_colours = "standard"       # of a proposed change: or "colour-blind" (D45)
    play_pen = false                  # only trying things out: a sign, and a tag on every verdict
    properties_opacity = 1.0          # the card's opacity, 0.2 to 1.0
    arrangements_space = true         # a layered graph may be shown as planes in space (D70);
                                      # false: flat and melded views only
    speak_at_start = true             # Speaking is on at every start (it still needs a voice
                                      # that is ready); false: as the last run left it; by hand

    rule_folders = ["~/prompts"]      # where else the rules of a model job's claims are looked
                                      # for, after the results themselves (D44); by hand

    [claude]
    model = "claude-opus-5-5"
    effort = "medium"                 # low, medium, high, xhigh, max
    max_tokens = 64000

    [llm.flash]                       # local model servers: the keys of local_llm.LocalLLMConfig
    url = "http://127.0.0.1:8080/v1"
    ssh_tunnel = "user@gpu-box.local"

    voice_order = ["workshop"]        # who reads callouts aloud, first to last (D42); this
                                      # computer's own voice is always the last
    recordings_mb = 500               # the size the library of recordings should stay under

    [voices.workshop]                 # a voice: a command or a server (``talk.voices``)
    kind = "http"
    url = "http://127.0.0.1:8880"

    [hearing]                         # what Listening hears with (D51)
    server = "speech-box.local:10300" # a speech server (Wyoming protocol)
    recorder = ""                     # a command that writes 16 kHz, mono, 16 bit sound without
                                      # a header; default: pw-record, else arecord

A key this version does not know changes nothing, and is kept when the file is written again
(``Settings.extra``), so a newer and an older version can share the file. ``voices``,
``voice_order``, ``recordings_mb``, ``rule_folders``, ``hearing`` and ``speak_at_start`` are written
by hand.

The hand-written ``sources.toml`` may list ``[llm.<name>]`` tables too; a name may be in only one
of the two files.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import tomli_w

from graphkit_core.exhibit.change_page import SETS, STANDARD
from graphkit_core.local_llm import LLMConfigError, LocalLLMConfig
from graphkit_core.talk.hearing import HearingConfig, HearingError
from graphkit_core.talk.speech import RATES
from graphkit_core.talk.voices import VoiceConfig, read_order, read_voices

THEMES = ("light", "dark")
CLAUDE_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MESSAGE_SIZES = ("compact", "normal", "large")
MIN_OPACITY = 0.2
PANEL_TEXT = (80, 250)  # percent
LONGEST_DELAY = 1000  # ms of a loudspeaker
PANEL_TEXT_USUAL = 140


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
    extra: dict[str, Any] = field(default_factory=dict)  # keys this version does not know


@dataclass(frozen=True)
class Settings:
    claude: ClaudeSettings = ClaudeSettings()
    start_chat: str = "claude"
    llms: dict[str, LocalLLMConfig] = field(default_factory=dict)
    author: str = ""
    work_items_dir: str = ""  # empty: found from the repository root (work_items.find_directory)
    theme: str = "dark"
    shared_parts_dir: str = ""  # empty: no shared parts on the job builder's search path
    editor_link: bool = False  # open the editor link (D18) at start
    classic_panels: bool = False  # show the Work items and Chat panels at start (VS Code has them)
    message_size: str = "compact"  # the graph's message box (D27)
    properties_shown: bool = False  # the selected node's properties are shown at all
    properties_floating: bool = True  # properties over the graph; False: docked beside it
    properties_opacity: float = 1.0  # the floating card's opacity
    make_room: bool = False  # the panels over the graph give way to the one in focus (D43)
    make_room_movement: bool = True  # and are seen moving
    change_colours: str = STANDARD  # of removed and added lines (D45)
    play_pen: bool = False  # only trying things out: what is written says so (D45)
    arrangements_space: bool = True  # layered graphs as planes in space may be offered (D70)
    panel_text: int = PANEL_TEXT_USUAL  # the panels' text size, percent of the desktop's font
    speech_delay: int = 0  # ms until the loudspeaker is heard (qt-graphkit D98)
    speech_rate: int = 0  # the pace of Speaking until the person moves its slider (D40, D42)
    voices: dict[str, VoiceConfig] = field(default_factory=dict)  # (D42)
    voice_order: tuple[str, ...] | None = None  # None: not given
    recordings_mb: int = 500
    hearing: HearingConfig = HearingConfig()  # (D51)
    rule_folders: tuple[str, ...] = ()  # where the rules of claims are looked for too (D44)
    extra: dict[str, Any] = field(default_factory=dict)  # keys this version does not know

    def voices_in_order(self) -> tuple[str, ...]:
        order = None if self.voice_order is None else list(self.voice_order)
        return read_order(order, self.voices)

    def with_hand_written(self, path: Path | None = None) -> Settings:
        """These settings, with what is only written by hand as it is in the file now: the file
        may have been edited since it was read. A file that cannot be read changes nothing."""
        path = path or settings_path()
        if not path.exists():
            return self
        try:
            now = load_settings(path)
        except (SettingsError, OSError):
            return self
        return replace(
            self,
            voices=now.voices,
            voice_order=now.voice_order,
            recordings_mb=now.recordings_mb,
            rule_folders=now.rule_folders,
            hearing=now.hearing,
            extra=now.extra,
            claude=replace(self.claude, extra=now.claude.extra),
        )

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> Settings:
        unknown = set(data) - (
            {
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
                "properties_shown",
                "properties_floating",
                "properties_opacity",
                "make_room",
                "make_room_movement",
                "change_colours",
                "play_pen",
                "arrangements_space",
                "panel_text",
                "speech_rate",
                "speech_delay",
                "voices",
                "voice_order",
                "recordings_mb",
                "rule_folders",
                "hearing",
            }
        )
        claude = dict(data.get("claude", {}))
        more = {k: v for k, v in claude.items() if k not in ("model", "effort", "max_tokens")}
        theme = data.get("theme", "dark")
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
        shown = data.get("properties_shown", False)
        if not isinstance(shown, bool):
            raise SettingsError("properties_shown is true or false")
        floating = data.get("properties_floating", True)
        if not isinstance(floating, bool):
            raise SettingsError("properties_floating is true or false")
        change_colours = data.get("change_colours", STANDARD)
        if change_colours not in SETS:
            raise SettingsError(f"change_colours is one of {', '.join(SETS)}")
        room = {
            "play_pen": data.get("play_pen", False),
            "make_room": data.get("make_room", False),
            "make_room_movement": data.get("make_room_movement", True),
            "arrangements_space": data.get("arrangements_space", True),
        }
        for name, value in room.items():
            if not isinstance(value, bool):
                raise SettingsError(f"{name} is true or false")
        opacity = data.get("properties_opacity", 1.0)
        if (
            isinstance(opacity, bool)
            or not isinstance(opacity, int | float)
            or not MIN_OPACITY <= opacity <= 1.0
        ):
            raise SettingsError(f"properties_opacity is a number from {MIN_OPACITY} to 1.0")
        panel_text = data.get("panel_text", PANEL_TEXT_USUAL)
        low, high = PANEL_TEXT
        if type(panel_text) is not int or not low <= panel_text <= high:
            raise SettingsError(f"panel_text is a whole number from {low} to {high} (percent)")
        speech_rate = data.get("speech_rate", 0)
        if type(speech_rate) is not int or not RATES[0] <= speech_rate <= RATES[1]:
            raise SettingsError(f"speech_rate is a whole number from {RATES[0]} to {RATES[1]}")
        speech_delay = data.get("speech_delay", 0)
        if type(speech_delay) is not int or not 0 <= speech_delay <= LONGEST_DELAY:
            raise SettingsError(f"speech_delay is a whole number from 0 to {LONGEST_DELAY} (ms)")
        order = data.get("voice_order")
        if order is not None and not (
            isinstance(order, list) and all(isinstance(n, str) for n in order)
        ):
            raise SettingsError("voice_order is a list of names")
        recordings_mb = data.get("recordings_mb", 500)
        if type(recordings_mb) is not int or recordings_mb < 0:
            raise SettingsError("recordings_mb is a whole number")
        rules = data.get("rule_folders", [])
        if not isinstance(rules, list) or not all(isinstance(f, str) and f for f in rules):
            raise SettingsError("rule_folders is a list of folders")
        try:
            llms = {
                name: LocalLLMConfig.from_mapping(name, cfg)
                for name, cfg in data.get("llm", {}).items()
            }
        except LLMConfigError as exc:
            raise SettingsError(str(exc)) from None
        return cls(
            ClaudeSettings(str(claude.get("model", CLAUDE_MODELS[0])), effort, max_tokens, more),
            str(data.get("start_chat", "claude")),
            llms,
            str(data.get("author", "")),
            str(data.get("work_items_dir", "")),
            theme,
            str(data.get("shared_parts_dir", "")),
            editor_link,
            classic_panels,
            message_size=message_size,
            properties_shown=shown,
            properties_floating=floating,
            properties_opacity=float(opacity),
            **room,
            change_colours=change_colours,
            panel_text=panel_text,
            speech_rate=speech_rate,
            speech_delay=speech_delay,
            voices=read_voices(data.get("voices", {})),
            voice_order=None if order is None else tuple(order),
            recordings_mb=recordings_mb,
            rule_folders=tuple(rules),
            hearing=_hearing(data.get("hearing", {})),
            extra={k: data[k] for k in sorted(unknown)},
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
            "properties_shown": self.properties_shown,
            "properties_floating": self.properties_floating,
            "properties_opacity": self.properties_opacity,
            "panel_text": self.panel_text,
            "claude": {
                "model": self.claude.model,
                "effort": self.claude.effort,
                "max_tokens": self.claude.max_tokens,
            }
            | self.claude.extra,
        }
        if self.speech_rate:  # left out at its default: an older app refuses keys it lacks
            data["speech_rate"] = self.speech_rate
        if self.speech_delay:
            data["speech_delay"] = self.speech_delay
        if self.make_room:
            data["make_room"] = True
        if not self.make_room_movement:
            data["make_room_movement"] = False
        if self.change_colours != STANDARD:
            data["change_colours"] = self.change_colours
        if self.play_pen:
            data["play_pen"] = True
        if not self.arrangements_space:
            data["arrangements_space"] = False
        if self.voice_order is not None:
            data["voice_order"] = list(self.voice_order)
        if self.recordings_mb != 500:
            data["recordings_mb"] = self.recordings_mb
        if self.rule_folders:
            data["rule_folders"] = list(self.rule_folders)
        if self.hearing != HearingConfig():
            data["hearing"] = {k: v for k, v in asdict(self.hearing).items() if v}
        if self.voices:
            data["voices"] = {name: dict(v.data) for name, v in self.voices.items()}
        if self.llms:
            data["llm"] = {name: cfg.to_mapping() for name, cfg in self.llms.items()}
        return self.extra | data


def _hearing(data: Any) -> HearingConfig:
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise SettingsError("[hearing]: server and recorder are texts")
    config = HearingConfig(data.get("server", ""), data.get("recorder", ""))
    try:
        config.address()
    except HearingError as exc:
        raise SettingsError(f"[hearing]: {exc}") from None
    return config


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
