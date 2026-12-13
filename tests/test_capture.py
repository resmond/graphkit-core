"""Hearing the person and the line where the words wait for Go (qt-graphkit D51). No microphone is
opened: the recorder is a script that plays made-up loudness, and the server is a thread here."""

import json
import socketserver
import sys
import threading
import time
from array import array

import pytest

from graphkit_core.settings.store import Settings, SettingsError
from graphkit_core.talk import Capture, HeardLog, Hearing, HearingConfig, Talk
from graphkit_core.talk.capture import Line, after_taken
from graphkit_core.talk.hearing import FRAME, SECOND, Stretches

LOUD = array("h", [4000, -4000] * (FRAME // 4)).tobytes()
QUIET = array("h", [8, -8] * (FRAME // 4)).tobytes()


def sound(seconds, frame=LOUD):
    return frame * round(seconds * 50)


# ---- the line ------------------------------------------------------------------------------
def test_a_word_is_settled_when_two_looks_agree_and_it_is_not_the_last():
    line = Line()
    line.so_far("The pump")
    assert (line.text, line.tail) == ("", "The")  # the last word is held back
    line.so_far("The pump stops")
    assert (line.text, line.tail) == ("The pump", "")
    line.so_far("The pump stopped when it")
    assert (line.text, line.tail) == ("The pump", "stopped when")
    line.ended("The pump stopped when empty.")
    assert (line.text, line.tail) == ("The pump stopped when empty.", "")
    line.so_far("And now then")
    assert line.shown == "The pump stopped when empty. And now"


def test_half_a_word_is_never_shown():
    line = Line()
    line.so_far("which other f***")
    assert line.shown == "which other"
    line.so_far("which other f*** call")
    assert line.shown == "which other"
    line.keep()  # nothing better comes
    assert line.text == "which other call"
    line = Line()
    line.so_far("which other fun")
    line.so_far("which other functions call this")
    assert (line.text, line.tail) == ("which other", "functions call")


def test_a_settled_word_heard_otherwise_later_is_neither_changed_nor_doubled():
    line = Line()
    line.so_far("you are right about it")
    line.so_far("you are right about it all")
    assert line.text == "you are right about it"
    line.ended("You're right about it all.")
    assert line.text == "you are right about it all."
    assert after_taken([], ["a"]) == 0 and after_taken(["a", "b"], ["a"]) == 1


def test_what_the_person_edits_is_kept_and_later_words_come_after_it():
    line = Line()
    line.so_far("show the second one")
    line.so_far("show the second won again please")
    assert (line.text, line.tail) == ("show the second", "won again")
    line.edited("Show the 2nd won again")  # only in the settled words
    assert (line.text, line.tail) == ("Show the 2nd", "won again")
    line.edited("Show the 2nd one again")  # in the faint ones too: all of it is theirs
    assert (line.text, line.tail) == ("Show the 2nd one again", "")
    line.so_far("show the second won again please now then")
    assert line.shown == "Show the 2nd one again please now"
    line.ended("Show the second one again please.")
    assert line.text == "Show the 2nd one again please"
    line.edited("")
    line.ended("More.")
    assert line.text == "More."


# ---- pauses --------------------------------------------------------------------------------
def test_a_pause_ends_a_stretch_and_silence_is_in_none():
    s = Stretches()
    assert s.feed(sound(2, QUIET)) == [] and not s.sound
    assert s.feed(sound(1) + sound(0.4, QUIET) + sound(1)) == [] and s.sound
    (done,) = s.feed(sound(3, QUIET))
    assert 2.6 < len(done) / SECOND < 3.0 and not s.sound  # a little quiet around it


def test_a_click_is_no_speech_and_a_long_stretch_is_cut():
    s = Stretches()
    s.feed(sound(1, QUIET))
    assert s.feed(sound(0.08) + sound(1, QUIET)) == [b""]
    lengths = [len(x) / SECOND for x in s.feed(sound(45))]
    assert lengths == [pytest.approx(20, abs=0.1)] * 2
    s.forget()
    s.feed(sound(13))
    assert len(s.feed(sound(0.3, QUIET))) == 1  # a brief pause will do now


def test_a_steady_noise_is_no_speech_and_speech_over_it_is():
    noise = array("h", [300, -300] * (FRAME // 4)).tobytes()
    s = Stretches()
    assert s.feed(sound(3, noise)) == [] and not s.sound
    assert len(s.feed(sound(2) + sound(2, noise))) == 1 and not s.sound


# ---- with a recorder and a server -------------------------------------------------------------
class Server(socketserver.ThreadingTCPServer):
    """Says a word of ``WORDS`` for each half second of sound."""

    WORDS = "one two three four five six seven eight nine ten".split()
    allow_reuse_address = daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Answers)
        self.sizes, self.delay, self.broken = [], 0.0, False
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Answers(socketserver.StreamRequestHandler):
    def handle(self):
        got = 0
        while line := self.rfile.readline():
            head = json.loads(line)
            got += len(self.rfile.read(head.get("payload_length", 0)))
            if head["type"] == "audio-stop":
                self.server.sizes.append(got)
                if self.server.broken:
                    return
                time.sleep(self.server.delay)
                words = self.server.WORDS[: round(2 * got / SECOND)]
                data = json.dumps({"text": " " + " ".join(words)}).encode()
                head = {"type": "transcript", "data_length": len(data)}
                self.wfile.write(json.dumps(head).encode() + b"\n" + data)
                return


@pytest.fixture
def server():
    s = Server()
    yield s
    s.shutdown()
    s.server_close()


class Loop:
    """``after`` and the thread that calls back."""

    def __init__(self):
        self.calls = []

    def after(self, seconds, call):
        item = [time.monotonic() + seconds, call]
        self.calls.append(item)
        return lambda: item in self.calls and self.calls.remove(item)

    def until(self, true, seconds=8):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "it did not happen"
            for item in [c for c in self.calls if c[0] <= time.monotonic()]:
                if item in self.calls:
                    self.calls.remove(item)
                    item[1]()
            time.sleep(0.005)


class Out:
    """Where Go sends it."""

    status, aim = "", "Go copies it."

    def __init__(self, sent):
        self.sent, self.watchers = sent, []

    def send(self, text):
        self.sent.append(text)
        return "clipboard", "Copied"

    def dismiss(self):
        self.status = ""


SCRIPT = """
import sys, time
frames = {"L": bytes.fromhex(%r), "q": bytes.fromhex(%r)}
for c in sys.argv[1]:  # a tenth of a second each, at five times the speed
    for _ in range(5):
        sys.stdout.buffer.write(frames[c])
    sys.stdout.buffer.flush()
    time.sleep(0.02)
time.sleep(60)
"""


@pytest.fixture
def make(tmp_path, server):
    script = tmp_path / "recorder.py"
    script.write_text(SCRIPT % (LOUD.hex(), QUIET.hex()))
    loop, made = Loop(), []

    def make(sound="", recorder="", address=""):
        address = address or f"127.0.0.1:{server.server_address[1]}"
        recorder = recorder or f"{sys.executable} {script} {sound}"
        talk = Talk(recogniser=Hearing(loop.after, HearingConfig(address, recorder)))
        capture = Capture(talk, loop.after, Out(sent))
        capture.log = HeardLog(tmp_path / "heard.jsonl")
        made.append(talk)
        return capture

    sent = []
    make.sent, make.loop, make.log = sent, loop, tmp_path / "heard.jsonl"
    yield make
    for talk in made:
        talk.close()


def test_words_appear_settle_and_wait_for_go(make, server, monkeypatch):
    monkeypatch.setattr("graphkit_core.talk.capture.NOTE_STAYS", 0.3)
    c, shown = make("q" * 5 + "L" * 30 + "q" * 12), []
    assert not c.shown
    c.changed = lambda: shown.append((c.line.text, c.line.tail))
    c.microphone()
    assert c.shown and c.listening
    make.loop.until(lambda: c.line.text == "one two three four five six seven")
    assert any(tail for _, tail in shown) and any(a and b for a, b in shown)
    time.sleep(0.1)
    assert make.sent == [] and not c.line.tail
    assert max(server.sizes) < 4 * SECOND  # the silence was not sent
    c.go()
    make.loop.until(lambda: make.sent)
    assert make.sent == ["one two three four five six seven"]
    assert c.note == "Copied" and c.line.shown == "" and c.listening
    make.loop.until(lambda: not c.note)
    (entry,) = map(json.loads, make.log.read_text().splitlines())
    assert entry["heard"] == entry["sent"] == make.sent[0] and entry["to"] == "clipboard"
    assert (
        set(entry) == {"time", "heard", "sent", "to", "go", "waited"} and entry["go"] == "pressed"
    )


def test_go_in_the_middle_waits_for_the_words_already_said(make, server):
    server.delay = 0.1
    c = make("L" * 90)
    c.microphone()
    make.loop.until(lambda: c.line.text)
    c.line.edited("1" + c.line.shown[3:])  # "one"
    c.go()
    assert c.going and not make.sent
    make.loop.until(lambda: make.sent)
    assert make.sent[0].startswith("1 two") and not c.line.text
    make.loop.until(lambda: c.line.shown)  # what is said after Go is for the next line
    assert json.loads(make.log.read_text())["heard"].startswith("one two")


def test_go_does_not_wait_for_a_slow_server_for_ever(make, server, monkeypatch):
    monkeypatch.setattr("graphkit_core.talk.capture.NOTE_STAYS", 0.3)
    monkeypatch.setattr("graphkit_core.talk.capture.GO_WAITS", 0.2)
    c = make("L" * 12 + "q" * 60)
    c.microphone()
    make.loop.until(lambda: c.line.tail)
    server.delay = 0.6
    seen = c.line.shown
    c.go()
    make.loop.until(lambda: make.sent)
    assert make.sent[0].startswith(seen)
    time.sleep(0.8)
    make.loop.until(lambda: not c.note)
    assert c.line.shown == ""  # the late answer is for a line that has gone


def test_the_microphone_off_keeps_the_last_words_and_the_window(make):
    c = make("L" * 90)
    c.microphone()
    make.loop.until(lambda: c.line.tail)
    recorder = c.talk.recogniser._run._recorder
    c.microphone()
    assert not c.listening and recorder.wait(2) is not None
    make.loop.until(lambda: not c.talk.words_may_come)
    assert c.line.text and not c.line.tail and c.shown


def test_discard_empties_the_line_and_then_puts_the_window_away(make, server):
    server.delay = 0.1
    c = make("L" * 12 + "q" * 60)
    c.microphone()
    make.loop.until(lambda: c.line.tail)
    c.discard()
    assert c.line.shown == "" and c.listening and c.shown
    with pytest.raises(AssertionError):  # the answer on its way is not wanted either
        make.loop.until(lambda: c.line.shown, 0.5)
    c.discard()
    assert not c.listening and not c.shown and not make.sent and not make.log.exists()


def test_typed_words_go_without_a_microphone(make):
    c = make(recorder="no-such-recorder")
    c.microphone()
    assert c.says == "Cannot hear you: no recorder (pw-record or arecord) found" and c.shown
    c.edited("typed")
    c.go()
    assert make.sent == ["typed"]


def test_a_dead_server_is_said_at_once_and_the_words_stay(make, server):
    c = make("q" * 50, address="127.0.0.1:9")
    c.microphone()
    make.loop.until(lambda: c.says)
    assert "the speech server cannot be reached" in c.says and not c.listening
    c = make("L" * 90)
    c.microphone()
    make.loop.until(lambda: c.line.tail)
    server.broken = True
    make.loop.until(lambda: c.says)
    assert c.says == "Cannot hear you: the speech server: the server hung up"
    assert c.line.text and not c.line.tail
    server.broken = False
    c.microphone()  # once more
    assert c.listening and not c.says


def test_a_recorder_that_ends_says_why(make, tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import sys; sys.exit('no such device')")
    c = make(recorder=f"{sys.executable} {bad}")
    c.microphone()
    make.loop.until(lambda: c.says)
    assert c.says == "Cannot hear you: the microphone cannot be heard (no such device)"


def test_nothing_is_heard_while_the_app_speaks(make, server):
    c = make("L" * 20 + "q" * 60)
    c.talk._reading = object()  # it is reading a callout
    c.microphone()
    with pytest.raises(AssertionError):
        make.loop.until(lambda: c.line.shown, 1)
    assert not server.sizes
    c.talk._reading = None


# ---- the trigger word (D52) ----------------------------------------------------------------------
@pytest.fixture
def voiced(make):
    """A line whose words the test puts in; the trigger is on."""
    c = make()
    c.talk.set_trigger("send", on=True)
    return c


@pytest.mark.parametrize("said", ["Go.", "go", "GO!", " Go... "])
def test_the_word_by_itself_sends_what_was_said_before_it(make, voiced, said):
    voiced._words("Tell me about Part.", True)
    voiced._words(said, False)
    voiced._words(said, True)
    assert make.sent == ["Tell me about Part."] and not voiced.line.shown
    entry = json.loads(make.log.read_text())
    assert entry["go"] == "spoken" and entry["heard"] == "Tell me about Part."


def test_the_word_in_a_sentence_sends_nothing(make, voiced):
    for said in ("Go back to the evidence.", "Where should this go?", "Go, go."):
        voiced._words(said, True)
    assert not make.sent
    assert voiced.line.text == "Go back to the evidence. Where should this go? Go, go."


@pytest.mark.parametrize(
    "said, sent",
    [
        ("Tell me about PARC. Go.", "Tell me about PARC."),
        ("Why does it use a macro? Go!", "Why does it use a macro?"),
        ('He said "stop." Go', 'He said "stop."'),
        ("Ready. Set. Go.", "Ready. Set."),
    ],
)
def test_the_word_as_the_last_sentence_of_a_finished_stretch(make, voiced, said, sent):
    """After a short pause the recogniser writes both in one."""
    for look in (said, f"{said} x", f"{said} x"):  # these may still change: nothing is sent
        voiced._words(look, False)
    assert not make.sent
    voiced._words(said, True)
    assert make.sent == [sent] and not voiced.line.shown
    assert json.loads(make.log.read_text())["heard"] == sent


@pytest.mark.parametrize(
    "said",
    [
        "Tell me where it should go.",
        "Where should this go?",
        "Ready, set, go.",
        "Go. Back to the evidence.",
        "Tell me about Part go.",
        "I would like to... go.",
        "It is done. Go on.",
    ],
)
def test_the_word_at_the_end_of_a_sentence_sends_nothing(make, voiced, said):
    voiced._words(said, True)
    assert not make.sent and voiced.line.text == said


def test_the_last_sentence_after_an_edit_is_not_sent_either(make, voiced):
    voiced._words("Show the second won please", False)
    voiced.edited("Show the 2nd")
    voiced._words("Show the second won please. Go.", True)
    assert not make.sent and voiced.says == "You changed the line: press Go"
    assert "Go" not in voiced.line.text


def test_off_at_first_and_with_an_empty_line_it_does_nothing(make, voiced):
    assert not make().talk.triggers["send"].on
    voiced._words("Go.", True)
    assert not make.sent and voiced.line.shown == "" and not voiced.note
    voiced.talk.set_trigger("send", on=False)
    voiced._words("Go.", True)
    assert not make.sent and voiced.line.shown == "Go."


def test_what_was_changed_by_hand_is_not_sent_by_voice(make, voiced):
    voiced._words("Show the second won.", True)
    voiced.edited("Show the second one.")
    voiced._words("Go.", True)
    assert not make.sent and voiced.says == "You changed the line: press Go"
    assert voiced.line.text == "Show the second one."
    voiced._words("Please.", True)  # words were heard since
    assert not voiced.says
    voiced._words("Go.", True)
    assert make.sent == ["Show the second one. Please."]


def test_another_word_or_two_and_no_whole_sentence(make, voiced):
    talk = voiced.talk
    assert talk.set_trigger("send", phrase=" over  and out ")
    for bad in ("", " . ", "one two three four", "x" * 31):
        assert not talk.set_trigger("send", phrase=bad)
    assert talk.triggers["send"].phrase == "over and out" and talk.triggers["send"].on
    voiced._words("One.", True)
    voiced._words("Over and out", False)
    voiced._words("Over and out then", False)  # some of it is settled already
    assert "Over and" in voiced.line.text
    voiced._words("Over and out.", True)
    assert make.sent == ["One."]


def test_the_word_and_its_switch_are_remembered(make, voiced):
    voiced.talk.set_trigger("send", phrase="send")
    other = make().talk
    other.restore(voiced.talk.remembered())
    assert other.triggers["send"].on and other.triggers["send"].phrase == "send"
    other.restore({"triggers": {"send": {"on": "yes", "phrase": 5}, "x": 1}})
    assert not other.triggers["send"].on and other.triggers["send"].phrase == "send"
    other.restore({"triggers": "?"})


# ---- the settings ----------------------------------------------------------------------------
def test_the_settings_name_the_server_and_the_recorder():
    data = {"hearing": {"server": "speech-box:10301"}}
    got = Settings.from_mapping(data)
    assert got.hearing.address() == ("speech-box", 10301)
    assert got.to_mapping()["hearing"] == data["hearing"]
    assert HearingConfig("speech-box").address() == ("speech-box", 10300)
    assert "hearing" not in Settings().to_mapping()
    assert Hearing(None, HearingConfig()).available() == "no speech server in the settings"
    for bad in ({"server": 5}, {"server": "speech-box:x"}, "speech-box"):
        with pytest.raises(SettingsError, match="hearing"):
            Settings.from_mapping({"hearing": bad})
