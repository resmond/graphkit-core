"""How loud a recording is, for the mark that moves with the voice (qt-graphkit D102)."""

import math
import struct
from array import array

import pytest

from graphkit_core.talk.loudness import STEP, level_at, loudness

RATE = 24000


def sound(path, *parts, size=None, channels=1, bits=16):
    """A WAV file: (seconds, how loud) one after the other, as a tone."""
    samples = array("h")
    for seconds, loud in parts:
        for n in range(round(seconds * RATE)):
            samples.extend([round(loud * 30000 * math.sin(n * 0.12))] * channels)
    data = samples.tobytes()
    told = len(data) if size is None else size
    head = struct.pack("<HHIIHH", 1, channels, RATE, 2 * RATE * channels, 2 * channels, bits)
    path.write_bytes(
        b"RIFF"
        + struct.pack("<I", 0xFFFFFFFF)
        + b"WAVEfmt "
        + struct.pack("<I", 16)
        + head
        + b"data"
        + struct.pack("<I", told)
        + data
    )
    return path


def test_it_follows_the_voice_and_falls_slowly(tmp_path):
    levels = loudness(sound(tmp_path / "a.wav", (0.4, 0), (0.4, 0.5), (0.8, 0)))
    assert len(levels) == round(1.6 / STEP)
    assert level_at(levels, 0.3) == 0 and level_at(levels, 0.7) > 0.95
    assert 0.05 < level_at(levels, 0.95) < 0.8 and level_at(levels, 1.55) < 0.02
    assert all(abs(b - a) <= 0.7 for a, b in zip(levels, levels[1:], strict=False))


def test_a_quiet_voice_moves_it_as_much_as_a_loud_one(tmp_path):
    quiet = loudness(sound(tmp_path / "a.wav", (0.3, 0.02), (0.3, 0.01)))
    loud = loudness(sound(tmp_path / "b.wav", (0.3, 1.0), (0.3, 0.5)))
    assert quiet == pytest.approx(loud, abs=0.02)


def test_a_stream_without_its_size_and_two_channels(tmp_path):
    plain = loudness(sound(tmp_path / "a.wav", (0.5, 0.5)))
    assert loudness(sound(tmp_path / "b.wav", (0.5, 0.5), size=0xFFFFFFFF)) == plain
    assert loudness(sound(tmp_path / "c.wav", (0.5, 0.5), channels=2)) == pytest.approx(plain)


def test_what_cannot_be_looked_at_is_not_known(tmp_path):
    (tmp_path / "a.mp3").write_bytes(b"\xff\xfb" * 40)
    assert loudness(tmp_path / "a.mp3") == () == loudness(tmp_path / "none.wav")
    assert loudness(sound(tmp_path / "b.wav", (0.1, 0.5), bits=24)) == ()
    assert set(loudness(sound(tmp_path / "c.wav", (0.2, 0)))) == {0.0}


def test_outside_the_recording_it_is_silent():
    assert level_at((1.0, 1.0), -1) == level_at((1.0, 1.0), 9) == level_at((), 0) == 0
    assert level_at((0.0, 1.0), STEP) == pytest.approx(0.5)
