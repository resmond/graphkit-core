"""Whether a voice said every line of a script, heard back (qt-graphkit D94)."""

import io
import math
import wave
from array import array

import pytest

from graphkit_core.sequence.run import ScriptRun
from graphkit_core.sequence.script import read_script
from graphkit_core.talk import Line, Recordings, Speaker, VoiceConfig
from graphkit_core.talk import making as M
from graphkit_core.talk.proof import NoSound, compare, prove, report


def sound(loud=8000, channels=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.setframerate(24000)
        wavy = (int(loud * math.sin(i / 20)) for i in range(24000) for _ in range(channels))
        f.writeframes(array("h", wavy).tobytes())
    return out.getvalue()


@pytest.fixture
def speaker(tmp_path):
    s = Speaker()
    s.connect(None, Recordings(tmp_path), NoSound())
    voices = {
        n: VoiceConfig(n, title=n.title(), kind="http", url="http://127.0.0.1:1", remote=False)
        for n in ("first", "second")
    }
    s.set_voices(voices, ("first", "second"))
    return s


def makes(monkeypatch, data, fails=()):
    def make(voice, text, _closing):
        if voice.name in fails:
            raise M.MakingError("nobody answers")
        return M.Made(data, "wav")

    monkeypatch.setattr(M, "make", make)


LINES = [Line("Tick the box."), Line("Take it away, all four.")]


def test_every_line_is_made_and_heard_back(speaker, monkeypatch):
    makes(monkeypatch, sound())
    said = iter(["Tick the box", "take it away. All 4!"])
    got = prove(speaker, LINES, lambda _sound, rate: next(said) if rate == 24000 else "")
    assert [(p.why, p.right, round(p.seconds)) for p in got] == [("", 1, 1)] * 2
    assert report(got, "First", True) == [
        "voice        First said 2 of 2 lines, 2 s, 0 to follow word by word; "
        "heard back, 2 word for word"
    ]


def test_another_voice_in_its_place_is_a_failure(speaker, monkeypatch):
    makes(monkeypatch, sound(), fails=("first",))
    got = prove(speaker, LINES)
    assert [p.why for p in got] == ["First failed: nobody answers"] * 2
    speaker.set_voices({}, ())
    assert all(p.why for p in prove(speaker, LINES))


def test_silence_and_wrong_words_are_failures(speaker, monkeypatch):
    makes(monkeypatch, sound(loud=20))
    assert prove(speaker, LINES[:1])[0].why == "its recording is silent"
    makes(monkeypatch, sound(channels=2))
    got = prove(speaker, LINES[1:], lambda _sound, _rate: "it away all four")
    assert got[0].why == "“take” was heard as “”" and round(got[0].seconds) == 1

    def nobody(_sound, _rate):
        raise OSError("no route")

    assert "not heard back: no route" in prove(speaker, LINES[1:], nobody)[0].why


def test_words_written_apart_are_the_same():
    assert compare("Untick it.", "Un-tick it") == (1.0, "")
    assert compare("Press Step back now", "press step pack now")[0] == 0.75


def test_a_detour_has_words_for_the_ear():
    script = read_script("""
kind = "guide script"
title = "T"
[[step]]
name = "a"
title = "A"
target = "card:a/b"
text = "Press it."
wait = "press"
[[step.detour]]
when = "hidden"
say = "Press **⋯**."
spoken = "Press the three dots."
""")
    assert ("Press **⋯**.", "Press the three dots.", "", "", "") in ScriptRun.words_of(script)
