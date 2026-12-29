"""Speaking, Listening and Selecting: the choices and rules, the text for the ear, the log, and
the first voice. Silent: the voices and the recogniser here are fakes, and the ``spd-say`` run is
a script that only writes down what it was given."""

import json
import os
import socketserver
import stat
import sys
import threading
import time

import pytest

from graphkit_core.talk import (
    HEARING,
    IDLE,
    LISTENING,
    OFF,
    ON,
    ONCE,
    SELECTING,
    SPEAKING,
    TALKING,
    WORKING,
    SpdSay,
    SpokenLog,
    Talk,
    speakable,
)
from graphkit_core.talk.emphasis import FULL

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="sockets and /proc")


class FakeVoice:
    name, settings = "fake", {"rate": 0}

    def __init__(self, why=""):
        self.why, self.said, self.stops, self.done = why, [], 0, None

    def available(self):
        return self.why

    def speak(self, text, done):
        self.said.append(text)
        self.done = done

    def stop(self):
        self.stops += 1


class FakeRecogniser:
    name = "fake"

    def __init__(self):
        self.why, self.ears, self.starts, self.stops = "", None, 0, 0

    def available(self):
        return self.why

    def start(self, ears):
        self.ears, self.starts = ears, self.starts + 1

    def stop(self):
        self.stops += 1


@pytest.fixture
def voice():
    return FakeVoice()


@pytest.fixture
def ear():
    return FakeRecogniser()


@pytest.fixture
def talk(voice, ear):
    return Talk(voice, ear)


def now(talk, name):
    row = talk.row(name)
    return row.choice, row.activity


def test_a_few_words_say_what_is_on(talk):
    assert talk.short() == [("idle", "Speaking off"), ("idle", "Listening off")]
    talk.choose("speaking", "on")
    talk.choose("selecting", "once")
    talk.callout("Hello.")
    first, *_, last = talk.short()
    assert first[0] == "talking" and first[1].startswith("Speaking now")
    assert last == ("idle", "Selecting once")


# ---- speaking -----------------------------------------------------------------------------
def test_everything_is_off_at_first_and_off_is_silent(talk, voice):
    talk.callout("Hello.")
    assert all((r.choice, r.activity) == (OFF, IDLE) for r in talk.rows()) and not voice.said


def test_on_reads_every_callout_and_the_open_one(talk, voice):
    talk.callout("One.")
    talk.choose(SPEAKING, ON)
    assert voice.said == ["One."] and now(talk, SPEAKING) == (ON, TALKING)
    voice.done("")
    assert now(talk, SPEAKING) == (ON, IDLE)
    talk.choose(SPEAKING, ON)  # it has been read
    assert voice.said == ["One."]
    talk.callout("Two.")
    assert voice.said == ["One.", "Two."] and voice.stops == 0


def test_once_reads_the_open_callout_again_or_waits_for_the_next(talk, voice):
    talk.choose(SPEAKING, ONCE)
    assert now(talk, SPEAKING) == (ONCE, IDLE) and not voice.said
    talk.callout("One.")
    assert now(talk, SPEAKING) == (ONCE, TALKING)
    voice.done("")
    assert now(talk, SPEAKING) == (OFF, IDLE)
    talk.choose(SPEAKING, ONCE)
    assert voice.said == ["One.", "One."]
    voice.done("")
    talk.callout("Two.")
    assert len(voice.said) == 2


def test_reading_stops_when_the_callout_goes_or_is_replaced_or_speaking_goes_off(talk, voice):
    talk.choose(SPEAKING, ON)
    talk.callout("One.")
    late = voice.done
    talk.callout("Two.")
    assert voice.stops == 1 and voice.said == ["One.", "Two."]
    late("")  # the first one's end, too late to mean anything
    assert now(talk, SPEAKING) == (ON, TALKING)
    talk.callout_gone()
    assert voice.stops == 2 and now(talk, SPEAKING) == (ON, IDLE)
    talk.callout("Three.")
    talk.choose(SPEAKING, OFF)
    assert voice.stops == 3 and now(talk, SPEAKING) == (OFF, IDLE)


def test_a_once_that_was_cut_off_is_used_up(talk, voice):
    talk.choose(SPEAKING, ONCE)
    talk.callout("One.")
    talk.callout("Two.")
    assert voice.said == ["One."] and now(talk, SPEAKING) == (OFF, IDLE)


def test_a_voice_that_is_missing_or_fails_says_why_and_can_be_tried_again(talk, voice):
    voice.why = "spd-say is not installed"
    talk.choose(SPEAKING, ON)
    talk.callout("One.")
    assert not voice.said and talk.row(SPEAKING).why == voice.why
    assert talk.row(SPEAKING).choice == ON
    assert talk.row(SPEAKING).status == "not connected: spd-say is not installed"
    voice.why = ""
    talk.choose(SPEAKING, ON)
    voice.done("no server")
    assert talk.row(SPEAKING).why == "no server"
    talk.choose(SPEAKING, ON)
    assert voice.said == ["One.", "One."] and talk.row(SPEAKING).ready


def test_a_voice_that_raises_does_not_stop_the_guide(talk, voice):
    voice.speak = lambda text, done: 1 / 0
    talk.choose(SPEAKING, ON)
    talk.callout("One.")
    assert "division" in talk.row(SPEAKING).why


def test_no_voice_at_all():
    talk = Talk()
    talk.choose(SPEAKING, ON)
    talk.callout("One.")
    assert talk.row(SPEAKING).why == "no voice yet" and talk.row(SPEAKING).activity == IDLE


# ---- listening ----------------------------------------------------------------------------
def test_without_a_recogniser_the_choice_changes_and_nothing_else_does(voice):
    talk = Talk(voice)
    talk.choose(LISTENING, ON)
    row = talk.row(LISTENING)
    assert (row.choice, row.activity, row.why) == (ON, IDLE, "no recogniser yet")
    assert row.status == "no recogniser yet" and talk.row(SPEAKING).status == "ready"


def test_on_hears_until_it_is_turned_off(talk, ear):
    heard = []
    talk.on_heard = heard.append
    talk.choose(LISTENING, ON)
    assert ear.starts == 1 and now(talk, LISTENING) == (ON, IDLE)  # chosen, not yet hearing
    ear.ears.hearing()
    assert now(talk, LISTENING) == (ON, HEARING)
    ear.ears.working()
    assert now(talk, LISTENING) == (ON, WORKING)
    ear.ears.heard("the second one")
    ear.ears.heard("go on")
    assert heard == ["the second one", "go on"] and now(talk, LISTENING) == (ON, IDLE)
    late = ear.ears
    talk.choose(LISTENING, OFF)
    assert ear.stops == 1
    late.hearing()
    late.heard("too late")
    assert now(talk, LISTENING) == (OFF, IDLE) and len(heard) == 2


def test_once_hears_one_remark_and_noise_is_not_one(talk, ear):
    talk.choose(LISTENING, ONCE)
    ear.ears.hearing()
    ear.ears.heard(" ")
    assert now(talk, LISTENING) == (ONCE, IDLE) and ear.stops == 0
    ear.ears.heard("yes")
    assert now(talk, LISTENING) == (OFF, IDLE) and ear.stops == 1 and talk.last_heard == "yes"


def test_a_recogniser_that_goes_away_starts_again_only_when_the_person_chooses(talk, ear):
    talk.choose(LISTENING, ON)
    ear.ears.hearing()
    ear.ears.unavailable("the microphone went")
    row = talk.row(LISTENING)
    assert (row.choice, row.activity, row.why) == (ON, IDLE, "the microphone went")
    assert ear.starts == 1 and ear.stops == 1
    talk.choose(LISTENING, ON)
    assert ear.starts == 2 and talk.row(LISTENING).ready


def test_speaking_waits_while_the_person_speaks_not_while_listening_is_on(talk, voice, ear):
    talk.choose(LISTENING, ON)
    talk.choose(SPEAKING, ONCE)
    talk.callout("One.")
    assert voice.said == ["One."]  # chosen is not hearing
    ear.ears.hearing()
    assert voice.stops == 1 and now(talk, SPEAKING) == (ONCE, IDLE)
    ear.ears.working()
    assert voice.said == ["One.", "One."] and now(talk, SPEAKING) == (ONCE, TALKING)
    ear.ears.hearing()
    talk.callout("Two.")  # opened meanwhile
    assert len(voice.said) == 2
    ear.ears.heard("")
    assert voice.said[-1] == "Two."


def test_the_guides_stop_silences_and_stops_listening_and_keeps_speakings_choice(talk, voice, ear):
    for name in (SPEAKING, LISTENING, SELECTING):
        talk.choose(name, ON)
    talk.callout("One.")
    talk.stopped()
    assert voice.stops == 1 and ear.stops == 1
    assert [r.choice for r in talk.rows()] == [ON, OFF, ON]


# ---- selecting, and what is kept ------------------------------------------------------------
def test_selecting_once_is_one_click(talk):
    talk.choose(SELECTING, ON)
    talk.marked()
    assert talk.row(SELECTING).choice == ON
    talk.choose(SELECTING, ONCE)
    talk.marked()
    assert talk.row(SELECTING).choice == OFF


def test_only_speaking_is_remembered(talk):
    for name in (SPEAKING, LISTENING, SELECTING):
        talk.choose(name, ON)
    assert talk.remembered()[SPEAKING] == ON and not {LISTENING, SELECTING} & set(talk.remembered())
    again = Talk(FakeVoice())
    again.restore({SPEAKING: ON, LISTENING: ON, SELECTING: ON})
    assert [r.choice for r in again.rows()] == [ON, OFF, OFF]
    talk.choose(SPEAKING, ONCE)
    assert talk.remembered()[SPEAKING] == OFF


def test_speaking_starts_on_at_every_start_unless_the_setting_says_false():
    from graphkit_core.talk.controls import speaks_at_start

    assert speaks_at_start({}) and speaks_at_start({"speak_at_start": True})
    assert not speaks_at_start({"speak_at_start": False})
    fresh = Talk(FakeVoice())
    fresh.restore({}, speak_at_start=speaks_at_start({}))
    assert fresh.row(SPEAKING).choice == ON
    left_off = Talk(FakeVoice())
    left_off.restore({SPEAKING: OFF}, speak_at_start=True)
    assert left_off.row(SPEAKING).choice == ON
    as_left = Talk(FakeVoice())
    as_left.restore({}, speak_at_start=speaks_at_start({"speak_at_start": False}))
    assert as_left.row(SPEAKING).choice == OFF
    remembered = Talk(FakeVoice())
    remembered.restore({SPEAKING: ON}, speak_at_start=False)
    assert remembered.row(SPEAKING).choice == ON


def test_watchers_hear_of_each_change_and_unknown_choices_are_refused(talk):
    seen = []
    talk.watch(lambda: seen.append(1))
    talk.choose(SELECTING, ON)
    assert seen
    with pytest.raises(ValueError):
        talk.choose(SPEAKING, "loud")


# ---- text for the ear -----------------------------------------------------------------------
@pytest.mark.parametrize(
    "shown, spoken",
    [
        ("Plain words, as they are.", "Plain words, as they are."),
        ("This is `App::DocumentObject`.", "This is App Document Object."),
        (
            "App::DocumentObject::getNameInDocument() too",
            "App Document Object get Name In Document too",
        ),
        ("Call `guide_point()` or snake_case_name.", "Call guide point or snake case name."),
        ("Press `Ctrl+Alt` or **Show in view**", "Press Ctrl plus Alt or Show in view"),
        ("# Title\nText\n\n- one\n- *two*\n- [x] three", "Title. Text. one. two. three."),
        ("1. First\n2. Second", "1. First. 2. Second."),
        ("a line\nthat goes on", "a line that goes on"),
        (
            "See [the page](https://example.org/a_b) or https://example.org/x.",
            "See the page or a link.",
        ),
        ("![a picture](x.png) here", "a picture here"),
        ("#1 is too small, not issue#2", "number 1 is too small, not issue#2"),
        ("View > Console -> done", "View, Console, done"),
        ("Look:\n```python\nx = 1\n```\nEasy.", "Look: The code is on the screen. Easy."),
        ("| Name | Size |\n|---|---|\n| Box | 3 |", "Name, Size. Box, 3."),
        ("> quoted\n\n---\nnext", "quoted. next"),
        ("2 * 3 * 4 and 5*6", "2 * 3 * 4 and 5*6"),
        ("**bold *and* more** ~~gone~~ \\*kept\\*", "bold and more gone *kept*"),
        ("<b>bold</b><br/> but a < b and <id>", "bold but a < b and <id>"),
        ("`**kwargs`", "**kwargs"),
        ("***", ""),
        ("", ""),
        ("-5 degrees, well-known", "-5 degrees, well-known"),
    ],
)
def test_speakable(shown, spoken):
    assert speakable(shown) == spoken


def test_spoken_text_has_no_control_characters():
    assert speakable("a\x00b\x1b[0m\tc") == "a b [0m c"


# ---- the log --------------------------------------------------------------------------------
def test_each_spoken_line_is_logged_once_with_a_key_for_its_words(voice, ear, tmp_path):
    path = tmp_path / "state" / "spoken.jsonl"
    talk = Talk(voice, ear, SpokenLog(path))
    talk.callout("Not said.")
    talk.callout_gone()
    talk.choose(SPEAKING, ON)
    talk.callout("Press `Accept`.")
    talk.choose(LISTENING, ON)
    ear.ears.hearing()
    ear.ears.working()  # read again from its start: the same line
    talk.callout("**Accept** it", "Press Accept.")
    first, second = (json.loads(line) for line in path.read_text().splitlines())
    assert len(voice.said) == 3
    assert first["shown"] == "Press `Accept`." and first["spoken"] == "Press Accept."
    assert first["voice"] == "fake" and first["settings"] == {"rate": 0} and first["time"]
    assert second["key"] == first["key"] and len(first["key"]) == 64
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_log_stays_small_and_keeps_the_newest(tmp_path):
    log = SpokenLog(tmp_path / "spoken.jsonl", max_bytes=3000)
    for i in range(60):
        log.add(f"line {i}", f"line {i}", "fake", {})
    lines = [json.loads(x) for x in log.path.read_text().splitlines()]
    assert log.path.stat().st_size <= 3000 and lines[-1]["spoken"] == "line 59"


def test_a_log_that_cannot_be_written_is_no_problem(tmp_path):
    (tmp_path / "file").write_text("")
    SpokenLog(tmp_path / "file" / "spoken.jsonl").add("a", "a", "fake", {})


# ---- the first voice, with a command and a server that make no sound ---------------------------
class Server(socketserver.ThreadingUnixStreamServer):
    """Answers as speech-dispatcher does: numbers in order, and it can cancel by number."""

    daemon_threads = True

    def __init__(self, path):
        self.number, self.cancelled, self.lock = 7, [], threading.Lock()
        self.others = 0  # programs that connect after the next question
        super().__init__(str(path), Connection)


class Connection(socketserver.StreamRequestHandler):
    def handle(self):
        with self.server.lock:
            self.server.number += 1
            mine = self.server.number
        for line in self.rfile:
            command = line.decode().strip()
            if command == "HISTORY GET CLIENT_ID":
                self.server.number += self.server.others
                self.server.others = 0
                self.wfile.write(f"245-{mine}\r\n245 OK CLIENT ID SENT\r\n".encode())
            elif command.startswith("CANCEL "):
                self.server.cancelled.append(int(command[7:]))
                self.wfile.write(b"213 OK CANCELED\r\n")


@pytest.fixture
def server(tmp_path, monkeypatch):
    s = Server(tmp_path / "s.sock")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("SPEECHD_ADDRESS", f"unix_socket:{tmp_path / 's.sock'}")
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def spd(tmp_path, monkeypatch):
    """A voice whose command connects (to the fake server), notes its arguments and waits."""
    monkeypatch.setenv("SPEECHD_ADDRESS", f"unix_socket:{tmp_path / 's.sock'}")
    command = tmp_path / "say"
    command.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, pathlib, socket, sys, time\n"
        f"here = pathlib.Path({str(tmp_path)!r})\n"
        "text = sys.argv[-1]\n"
        "if text == 'fail': sys.exit('no server\\nFailed to connect')\n"
        "s = socket.socket(socket.AF_UNIX); s.connect(str(here / 's.sock'))\n"
        "(here / 'said').open('a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "time.sleep(0.2 if text == 'short' else 20)\n"
    )
    command.chmod(0o755)
    timers = []
    voice = SpdSay(lambda seconds, call: timers.append(call), 30, str(command))
    voice.timers = timers
    voice.log = tmp_path / "said"
    return voice


def until(true, voice, seconds=10):
    limit = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < limit
        for call in [voice.timers.pop() for _ in voice.timers[:]]:
            call()
        time.sleep(0.02)


@linux
def test_spd_say_is_given_the_text_as_one_argument_and_says_when_it_is_done(spd, server):
    ended = []
    began = time.monotonic()
    spd.speak("short", ended.append)
    assert time.monotonic() - began < 0.1  # it does not hold up the window
    until(lambda: ended, spd)
    said = json.loads(spd.log.read_text())
    assert ended == [""] and said[-2:] == ["--", "short"] and said[said.index("--rate") + 1] == "30"
    assert not server.cancelled


@linux
def test_stop_cancels_our_own_number_only(spd, server):
    ended = []
    spd.speak("$(echo a long one); --cancel", ended.append)
    until(lambda: spd.log.exists(), spd)
    reading = spd._reading
    spd.stop()
    reading.join(5)
    assert not reading.is_alive() and json.loads(spd.log.read_text())[-1].startswith("$(echo")
    ours = server.cancelled[0]
    assert set(server.cancelled) == {ours} and 7 < ours < server.number
    for call in spd.timers:
        call()
    assert not ended  # stopped, not ended


@linux
def test_when_the_number_is_unsure_nothing_is_cancelled(spd, server):
    server.others = 1  # another program connects after we asked, before spd-say does
    spd.speak("a long one", lambda problem: None)
    until(lambda: spd.log.exists(), spd)
    time.sleep(0.3)
    reading = spd._reading
    spd.stop()
    reading.join(5)
    assert not reading.is_alive() and not server.cancelled


@linux
def test_spd_say_that_fails_or_is_missing_says_why(spd):
    ended = []
    spd.speak("fail", ended.append)
    until(lambda: ended, spd)
    assert ended == ["spd-say: Failed to connect"] and spd.available() == ""
    assert SpdSay(None, command="no-such-command-here").available().endswith("is not installed")


def test_what_is_heard_now_follows_the_clock_and_the_loudspeaker(voice):
    """The eye follows the voice (qt-graphkit D98); this one tells no times: by sentences."""
    talk, now = Talk(voice), [100.0]
    talk.speaker.clock = lambda: now[0]
    talk.choose(SPEAKING, ON)
    talk.callout("Shown", "Here it begins. And here it ends.")
    assert talk.aloud().lit == ((0, 15, FULL),)
    now[0] += 1.3
    assert talk.aloud().lit == ((16, 33, FULL),)
    talk.speaker.delay = 0.5  # a wireless loudspeaker: it is heard later
    assert talk.aloud().lit == ((0, 15, FULL),)
    voice.done("")
    assert not talk.aloud().lit and not talk.speaker.lit()


def test_who_goes_on_in_the_middle_is_followed_from_there(voice):
    talk, now = Talk(voice), [100.0]
    speaker = talk.speaker
    speaker.clock = lambda: now[0]
    text = "Here it begins. And here it ends."
    speaker.speak(talk.lines(text)[0], lambda _p: None, since=16)
    assert voice.said == ["And here it ends."]
    ((start, end, _),) = speaker.lit()
    assert text[start:end] == "And here it ends."


def test_a_box_shows_the_voices_own_words_only_while_there_is_a_voice(voice):
    talk = Talk(voice)
    talk.callout("Shown", "Words for the ear.")
    assert talk.own_words("Shown") == ""  # Speaking is off
    talk.choose(SPEAKING, ON)
    talk.callout("Shown", "Words for the ear.")
    assert talk.own_words("Shown") == "Words for the ear."
    assert talk.own_words("An aside") is None  # it is not this one that is read
    talk.callout("Shown, and read as it is")
    assert talk.own_words("Shown, and read as it is") == ""
    talk.callout_gone()
    assert talk.own_words("Shown") is None


def test_a_question_with_words_for_the_ear_is_asked_after_the_rest(voice):
    talk = Talk(voice)
    talk.choose(SPEAKING, ON)
    talk.callout("Shown", "What it is.", question="Well?", spoken_question="Do you like it?")
    assert voice.said == ["What it is."] and not talk.aloud().asks
    voice.done("")
    assert voice.said[-1] == "Do you like it?"
    aloud = talk.aloud()
    assert aloud.asks and aloud.text == "Do you like it?"
    assert talk.own_words("Shown") == "What it is."  # the box keeps to what it explains
    voice.done("")
    assert talk.aloud().text == "What it is." and talk.aloud().state == "said"
    talk.callout("Shown", "What it is.", question="Well?")  # as before: only on request
    voice.done("")
    assert voice.said[-1] == "What it is."


def test_the_box_that_goes_along_has_its_words_before_it_arrives(voice):
    talk = Talk(voice)
    talk.choose(SPEAKING, ON)
    talk.coming("Shown", "Words for the ear.")
    assert talk.own_words("Shown") == "Words for the ear."
    talk.not_coming()
    assert talk.own_words("Shown") is None


def test_the_computers_own_voice_only_says_that_it_speaks(voice):
    """It gives no recording to look at, and has no name."""
    talk = Talk(voice)
    talk.choose(SPEAKING, ON)
    talk.callout("Shown", "Words for the ear.")
    assert talk.aloud().loud == 0.5 and talk.speaker.who() == ""
    voice.done("")
    assert talk.aloud().loud == 0
