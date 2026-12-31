"""Settings: the per-user file, keys in the keyring, the dialog, and the window applying them."""

import stat

import keyring
import pytest
from keyring.backends import fail

from graphkit_core.claude_chat import ClaudeBackend
from graphkit_core.local_llm import LocalLLMConfig
from graphkit_core.settings import keys
from graphkit_core.settings.store import (
    ClaudeSettings,
    Settings,
    SettingsError,
    load_settings,
    save_settings,
    settings_path,
)

FLASH = LocalLLMConfig.from_mapping(
    "flash",
    {"url": "http://127.0.0.1:8080/v1", "ssh_tunnel": "me@gpu.local", "timeout": 600},
)


def test_defaults_when_there_is_no_file():
    assert not settings_path().exists()
    assert load_settings() == Settings()


def test_save_and_load_round_trip(tmp_path):
    s = Settings(ClaudeSettings("claude-sonnet-5-5", "high", 32000), "llm:flash", {"flash": FLASH})
    path = save_settings(s)
    assert path == settings_path()
    assert load_settings() == s
    assert stat.S_IMODE(path.stat().st_mode) == 0o600  # the user's own
    text = path.read_text()
    assert "ssh_tunnel" in text and "api_key" not in text


def test_graph_overlay_settings_round_trip():
    assert (Settings().message_size, Settings().properties_floating) == ("compact", True)
    assert Settings().properties_shown is False  # the panel stays away until it is switched on
    s = Settings(
        message_size="large",
        properties_shown=True,
        properties_floating=False,
        properties_opacity=0.8,
    )
    save_settings(s)
    assert load_settings() == s
    settings_path().write_text("properties_floating = false")  # a file from before the switch
    assert load_settings().properties_shown is False
    settings_path().write_text("properties_opacity = 1")  # a whole number is a number
    assert load_settings().properties_opacity == 1.0


def test_rule_folders_are_a_list_written_by_hand_and_kept():
    assert Settings().rule_folders == () and "rule_folders" not in Settings().to_mapping()
    settings_path().write_text('rule_folders = ["~/prompts"]')
    s = load_settings()
    assert s.rule_folders == ("~/prompts",) and not s.extra
    assert Settings(theme="dark").with_hand_written().rule_folders == ("~/prompts",)
    save_settings(s)
    assert load_settings() == s
    for wrong in ('"~/prompts"', "[1]", '[""]'):
        settings_path().write_text(f"rule_folders = {wrong}")
        with pytest.raises(SettingsError, match="rule_folders is a list"):
            load_settings()


def test_local_llm_config_to_mapping_round_trips():
    full = LocalLLMConfig.from_mapping(
        "x",
        {
            "url": "http://h:1/v1",
            "model": "m",
            "tools": False,
            "max_tokens": 10,
            "context_tokens": 4096,
            "title": "T",
            "api_key_command": "pass show x",
        },
    )
    for cfg in (FLASH, full):
        assert LocalLLMConfig.from_mapping(cfg.name, cfg.to_mapping()) == cfg
    assert FLASH.to_mapping() == {
        "url": "http://127.0.0.1:8080/v1",
        "ssh_tunnel": "me@gpu.local",
        "timeout": 600.0,
    }


@pytest.mark.parametrize(
    "text, message",
    [
        ('[claude]\neffort = "huge"', "effort"),
        ('voice_order = "narrator"', "voice_order"),
        ('[llm.x]\nurl = "ftp://h"', "url"),
        ('[llm.x]\nurl = "http://h/v1"\napi_key = "k"', "no keys"),
        ("not toml [", "settings.toml"),
        ('message_size = "huge"', "message_size"),
        ('properties_shown = "no"', "properties_shown"),
        ("properties_floating = 1", "properties_floating"),
        ("properties_opacity = 0.1", "properties_opacity"),
        ("properties_opacity = true", "properties_opacity"),
    ],
)
def test_bad_settings_are_refused(text, message):
    settings_path().write_text(text)
    with pytest.raises(SettingsError, match=message):
        load_settings()


def test_keys_live_in_the_keyring(memory_keyring):
    assert keys.get_key(keys.CLAUDE) is None
    keys.set_key(keys.CLAUDE, "sk-ant-1")
    assert memory_keyring.entries[("qt-graphkit-app", "anthropic-api-key")] == "sk-ant-1"
    assert keys.get_key(keys.CLAUDE) == "sk-ant-1"
    keys.delete_key(keys.CLAUDE)
    keys.delete_key(keys.CLAUDE)  # nothing stored: no error
    assert keys.get_key(keys.CLAUDE) is None


def test_without_a_keyring_keys_are_not_stored():
    keyring.set_keyring(fail.Keyring())
    assert keys.store_name() is None
    with pytest.raises(keys.KeyStoreError, match="no keyring"):
        keys.set_key(keys.CLAUDE, "sk-ant-1")


def test_claude_backend_uses_the_key_it_is_given():
    b = ClaudeBackend(api_key=lambda: "sk-ant-given")
    assert b._make_client().api_key == "sk-ant-given"


def test_haiku_is_asked_without_fallback():
    assert ClaudeBackend().uses_fallback
    b = ClaudeBackend(model="claude-haiku-5-5")
    assert not b.uses_fallback
    assert not {"betas", "fallbacks"} & set(b._request([]))


def test_unknown_theme_is_refused():
    settings_path().write_text('theme = "purple"')
    with pytest.raises(SettingsError, match="theme"):
        load_settings()


def test_panel_text_is_a_percentage():
    assert Settings.from_mapping({}).panel_text == 140
    assert Settings.from_mapping({"panel_text": 180}).to_mapping()["panel_text"] == 180
    for bad in (20, 400, 1.4, True, "big"):
        with pytest.raises(SettingsError):
            Settings.from_mapping({"panel_text": bad})


def test_the_loudspeakers_delay_is_written_only_when_there_is_one():
    assert "speech_delay" not in Settings().to_mapping()
    assert Settings.from_mapping({"speech_delay": 180}).to_mapping()["speech_delay"] == 180
    for bad in (-1, 5000, 0.2, True):
        with pytest.raises(SettingsError, match="speech_delay"):
            Settings.from_mapping({"speech_delay": bad})


def test_speech_rate_is_written_only_when_it_is_not_the_voices_own():
    assert "speech_rate" not in Settings().to_mapping()  # an older app refuses unknown keys
    assert Settings.from_mapping({"speech_rate": 40}).to_mapping()["speech_rate"] == 40
    for bad in (-101, 101, 1.5, "fast", True):
        with pytest.raises(SettingsError, match="speech_rate"):
            Settings.from_mapping({"speech_rate": bad})


def test_making_room_is_written_only_when_it_is_chosen():
    assert not [k for k in Settings().to_mapping() if k.startswith("make_room")]
    chosen = {"make_room": True, "make_room_movement": False}
    assert chosen.items() <= Settings.from_mapping(chosen).to_mapping().items()
    with pytest.raises(SettingsError, match="make_room"):
        Settings.from_mapping({"make_room": "yes"})


def test_change_colours_and_play_pen_are_written_only_when_chosen():
    assert not {"change_colours", "play_pen"} & set(Settings().to_mapping())
    chosen = {"change_colours": "colour-blind", "play_pen": True}
    assert chosen.items() <= Settings.from_mapping(chosen).to_mapping().items()
    for bad in ({"change_colours": "pink"}, {"play_pen": "yes"}):
        with pytest.raises(SettingsError, match=next(iter(bad))):
            Settings.from_mapping(bad)
