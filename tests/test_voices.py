"""The voices of the settings (D42): recordings made once, who speaks when one cannot, what may be
sent, the two tiers, and comparing. No sound and no network: the player only notes what it would
play, a command voice is a small script, and the server is on this computer."""

import base64
import io
import json
import os
import stat
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest
from test_guide import FakeDisplay
from test_talk import FakeRecogniser, FakeVoice

from graphkit_core.guide import Guide, GuideError
from graphkit_core.settings.store import Settings, load_settings, save_settings, settings_path
from graphkit_core.talk import (
    ALL,
    IDLE,
    LISTENING,
    MORE,
    OFF,
    ON,
    ONCE,
    SPEAKING,
    STOP_READING,
    TALKING,
    WORKING,
    Ahead,
    FoundPlayer,
    Line,
    Preferences,
    Recordings,
    SpokenLog,
    Talk,
    pace_of,
    rate_of,
    read_order,
    read_voices,
)
from graphkit_core.talk.recordings import month_now


def wav() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * 800)
    return out.getvalue()


class FakePlayer:
    def __init__(self):
        self.why, self.played, self.stops, self.done = "", [], 0, None

    def available(self):
        return self.why

    def note(self, pace):
        return ""

    def play(self, path, pace, done):
        self.played.append((path, pace))
        self.done = done

    def stop(self):
        self.stops += 1


SCRIPT = """#!{python}
import pathlib, sys, time
here = pathlib.Path({folder!r})
text = sys.stdin.read()
with (here / "asked").open("a") as f:
    f.write(text + "\\n")
word = text.split()[0].strip(".") if text.split() else ""
if word == "Broken":
    sys.exit("first line\\nno such speaker")
if word == "Silent":
    sys.exit(0)
if word == "Noise":
    print("this is not sound")
    sys.exit(0)
if word == "Slow":
    time.sleep(0.5)
if word == "Never":
    time.sleep(60)
sys.stdout.buffer.write((here / "sound.wav").read_bytes())
"""


@pytest.fixture
def studio(tmp_path):
    """A talk with this computer's (fake) voice, a library, and timers run by hand."""
    (tmp_path / "sound.wav").write_bytes(wav())
    script = tmp_path / "narrate"
    script.write_text(SCRIPT.format(python=sys.executable, folder=str(tmp_path)))
    script.chmod(0o755)
    s = SimpleNamespace(folder=tmp_path, timers=[], player=FakePlayer(), own=FakeVoice())
    s.command = [str(script), "--voice", "warm"]
    s.library = Recordings(tmp_path / "speech")
    s.log = SpokenLog(tmp_path / "spoken.jsonl")
    s.preferences = Preferences(tmp_path / "preferences.jsonl")
    s.talk = Talk(s.own, FakeRecogniser(), s.log, s.preferences)
    s.speaker = s.talk.speaker
    s.speaker.connect(lambda seconds, call: s.timers.append(call), s.library, s.player)

    def voices(order=None, **tables):
        found = read_voices(tables)
        s.speaker.set_voices(found, read_order(order, found))

    def narrator(**more):
        return {"title": "Narrator", "kind": "command", "command": s.command} | more

    def until(true, seconds=10):
        limit = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < limit, s.talk.row(SPEAKING)
            for call in [s.timers.pop(0) for _ in s.timers[:]]:
                call()
            time.sleep(0.01)

    def asked():
        file = tmp_path / "asked"
        return file.read_text().splitlines() if file.exists() else []

    def settle():  # every request has ended
        until(lambda: all(m.ended.is_set() for m in s.speaker._making.values()))

    s.voices, s.narrator, s.until, s.asked, s.settle = voices, narrator, until, asked, settle
    yield s
    s.talk.close()


# ---- made once, played, kept --------------------
def test_a_command_voice_is_recorded_once_and_played_at_the_pace(studio):
    s = studio
    s.voices(narrator=s.narrator(remote=True, paid=True))
    s.talk.choose(SPEAKING, ON)
    began = time.monotonic()
    s.talk.callout("**Shown** `x::y`", "Said $(echo aloud); --help.")
    assert time.monotonic() - began < 0.1 and s.talk.row(SPEAKING).activity == WORKING
    s.until(lambda: s.player.played)
    row = s.talk.row(SPEAKING)
    assert (row.activity, row.status) == (TALKING, "Narrator") and not s.own.said
    s.player.done("")
    assert s.talk.row(SPEAKING).activity == IDLE
    s.talk.set_pace(1.5)
    s.talk.callout("Something else", "Said $(echo aloud); --help.")  # no thread, no wait
    path, pace = s.player.played[1]
    assert path == s.player.played[0][0] and pace == 1.5
    assert s.asked() == ["Said $(echo aloud); --help."]  # as it is: no shell
    (entry,) = [json.loads(x) for x in (s.folder / "speech/index.jsonl").read_text().splitlines()]
    assert entry["text"] == s.asked()[0] and entry["voice"] == "narrator" and entry["paid"]
    assert entry["characters"] == len(entry["text"]) and entry["made"] and entry["seconds"] >= 0
    assert path.read_bytes() == wav()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    logged = [json.loads(x) for x in s.log.path.read_text().splitlines()]
    assert [e["voice"] for e in logged] == ["narrator"] * 2


def test_the_voice_that_speaks_is_named_and_its_loudness_goes_with_its_pace(studio):
    """For the mark that moves with it (qt-graphkit D102)."""
    s, now = studio, [100.0]
    with wave.open(str(s.folder / "sound.wav"), "wb") as w:  # a second of silence, one of sound
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(bytes(16000) + b"\x00\x40\x00\xc0" * 4000)
    s.voices(narrator=s.narrator(title="Ada (local)"))
    s.speaker.clock = lambda: now[0]
    s.talk.choose(SPEAKING, ON)
    s.talk.set_pace(1.25)
    assert s.speaker.who() == "Ada" and s.speaker.loud() == 0
    s.talk.callout("Shown", "Words.")
    s.until(lambda: s.player.played)
    now[0] += 0.5
    assert s.talk.aloud().loud == 0
    now[0] += 0.8  # 1.3 s, less the player's start: 1.5 s of the recording at this pace
    assert s.talk.aloud().loud > 0.9
    s.player.done("")
    assert s.speaker.loud() == 0


def test_a_recording_is_another_one_for_another_voice_or_setting_not_for_another_place(studio):
    s = studio

    def key(**table):
        return read_voices({"a": s.narrator(**table)})["a"].settings

    assert key() == key(command=["/elsewhere/narrate", "--voice", "warm"])
    assert key() != key(command=[s.command[0], "--voice", "cold"])
    assert key() != key(settings={"mood": "calm"})
    http = {"kind": "http", "url": "http://one:1", "voice": "v"}
    assert (
        read_voices({"a": http})["a"].settings
        == read_voices({"a": http | {"url": "http://two:2/v1/"}})["a"].settings
    )


def test_it_is_made_while_the_pointer_glides_and_only_if_speaking_is_not_off(studio):
    s = studio
    s.voices(narrator=s.narrator())
    display = FakeDisplay()
    guide = Guide(display)
    guide.talk = s.talk
    guide.start("Lenses")
    display.answer("choice", "Start")
    display.slow = True
    guide.point("lenses.show", "Text", "Off.")
    s.settle()
    assert not s.asked()
    display.arrive()
    s.talk.choose(SPEAKING, ON)
    s.player.played.clear()
    guide.point("lenses.show", "Text", "On its way.")
    s.until(lambda: "On its way." in s.asked())
    s.settle()
    assert s.talk.row(SPEAKING).activity == IDLE  # nothing is said before it arrives
    display.arrive()
    s.until(lambda: s.player.played)
    assert s.asked().count("On its way.") == 1


# ---- who speaks when one cannot --------------------
@pytest.mark.parametrize(
    "text, why",
    [
        ("Broken one.", "failed: no such speaker"),
        ("Silent one.", "failed: gave nothing"),
        ("Noise.", "failed: gave no WAV or MP3 file"),
        ("Slow one.", "took longer than 0.2 s"),
    ],
)
def test_the_next_voice_says_the_same_line_and_the_row_says_why(studio, text, why):
    s = studio
    s.voices(narrator=s.narrator(slow_after=0.2))
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", text)
    s.until(lambda: s.own.said)
    assert s.own.said == [text] and not s.player.played
    assert s.talk.row(SPEAKING).status == f"This computer. Narrator {why}"
    s.settle()
    s.own.done("")
    if text.startswith("Slow"):  # what it was making is kept
        s.talk.callout("Shown", text)
        assert s.player.played and len(s.asked()) == 1


def test_a_voice_that_hangs_is_ended_with_what_it_started(studio):
    s = studio
    s.voices(narrator=s.narrator(slow_after=0.1, timeout=0.3))
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Never.")
    s.until(lambda: s.own.said)
    (doing,) = s.speaker._making.values()
    assert doing.ended.wait(5) and "within 0.3 s" in doing.why


def test_voices_that_are_not_set_up_or_missing_are_passed_over_in_the_order(studio):
    s = studio
    s.voices(
        ["gone", "odd", "third"],
        gone={"kind": "command", "command": ["no-such-program-here"]},
        odd={"kind": "telepathy"},
        third=s.narrator(title="Third"),
        unlisted=s.narrator(title="Unlisted"),
    )
    assert s.speaker.chain() == ["gone", "odd", "third", "computer"]
    assert s.speaker.names() == ["gone", "odd", "third", "unlisted", "computer"]
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Hello.")
    s.until(lambda: s.player.played)
    status = s.talk.row(SPEAKING).status
    assert status.startswith("Third. gone is missing") and "odd is not set up: kind" in status


def test_the_picked_voice_goes_first_and_this_computers_is_alone(studio):
    s = studio
    s.voices(one=s.narrator(), two=s.narrator())
    s.talk.set_voice("two")
    assert s.speaker.chain() == ["two", "computer"]  # not back up the list: that may cost money
    s.talk.set_voice("computer")
    assert s.speaker.chain() == ["computer"]
    s.talk.set_voice("no longer there")
    assert s.speaker.chain() == ["one", "two", "computer"]


def test_without_a_player_or_with_one_that_fails_this_computers_voice_speaks(studio):
    s = studio
    s.voices(narrator=s.narrator())
    s.talk.choose(SPEAKING, ON)
    s.player.why = "nothing to play with"
    s.talk.callout("Shown", "Hello.")
    assert s.own.said == ["Hello."] and not s.asked()
    s.player.why = ""
    s.talk.callout("Shown", "Hello again.")
    s.until(lambda: s.player.played)
    s.player.done("could not be played: no sound card")
    assert s.own.said[-1] == "Hello again."


def test_when_no_voice_can_the_row_gives_every_reason(studio):
    s = studio
    s.voices(narrator=s.narrator())
    s.own.why = "spd-say is not installed"
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Broken.")
    s.until(lambda: s.talk.row(SPEAKING).why)
    why = s.talk.row(SPEAKING).why
    assert "Narrator failed" in why and "This computer spd-say is not installed" in why


# ---- what may be sent --------------------
def test_a_remote_voice_is_never_given_text_made_from_a_callout_or_a_question(studio):
    s = studio
    s.voices(narrator=s.narrator(remote=True))
    s.talk.set_questions(True)
    s.talk.choose(SPEAKING, ON)
    s.talk.coming("Private `code` on the screen", question="Is it right?")
    s.talk.callout("Private `code` on the screen", question="Is it right?")
    assert s.own.said == ["Private code on the screen"]
    s.own.done("")
    assert s.own.said[-1] == "Is it right?"
    assert "only given text written to be spoken" in s.talk.row(SPEAKING).status
    s.own.done("")
    s.talk.say_again("narrator")  # nor when the person asks for it
    s.settle()
    assert not s.asked() and not s.library.sent()
    assert "only given text written" in s.talk.row(SPEAKING).status
    s.talk.callout("Private `code`", "Written to be said.", "And the rest.", "Is it right?")
    s.until(lambda: s.player.played)
    s.player.done("")
    s.settle()
    assert set(s.asked()) == {"Written to be said.", "And the rest."}


def test_a_voice_is_remote_unless_the_settings_say_it_is_not(studio):
    s = studio
    s.voices(narrator=s.narrator())
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("From the screen")
    assert s.own.said
    s.voices(narrator=s.narrator(remote=False))
    s.talk.callout("From the screen")
    s.until(lambda: s.player.played)
    assert s.asked() == ["From the screen"]


# ---- what it costs --------------------
def test_the_monthly_limit_stops_requests_not_recordings(studio):
    s = studio
    s.voices(narrator=s.narrator(paid=True, monthly_characters=10))
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Eight ch")
    s.until(lambda: s.player.played)
    assert s.library.sent() == {month_now(): {"narrator": 8}}
    s.talk.callout("Shown", "Too much")
    assert s.own.said == ["Too much"] and s.asked() == ["Eight ch"]
    assert s.talk.row(SPEAKING).status == "This computer. Narrator is over its limit for this month"
    s.talk.callout("Shown", "Eight ch")  # it is there already
    assert len(s.player.played) == 2


def test_what_each_voice_used_is_told_by_month(studio, monkeypatch):
    s = studio
    monkeypatch.setattr("graphkit_core.talk.recordings.month_now", lambda: "2027-01")
    found = read_voices({"n": s.narrator(monthly_characters=5), "odd": {}})
    (s.folder / "speech").mkdir()
    (s.folder / "speech/sent.jsonl").write_text(
        '{"time": "2027-01-03T10:00:00+00:00", "voice": "n", "characters": 6}\n'
        '{"time": "2026-12-31T10:00:00+00:00", "voice": "n", "characters": 2}\n'
        '{"time": "2026-12-31T10:00:00+00:00", "voice": "old", "characters": 3}\n'
    )
    n, odd, old = s.library.use(found, ["n"])
    assert n.sent == {"2027-01": 6, "2026-12": 2, "2026-11": 0} and "over its limit" in n.why
    assert "not set up" in odd.why and old.why == "no longer in the settings"


def test_characters_are_counted_before_they_are_sent_also_when_it_fails(studio):
    s = studio
    s.voices(narrator=s.narrator())
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Broken.")
    s.until(lambda: s.own.said)
    assert s.library.sent()[month_now()] == {"narrator": len("Broken.")} and len(s.asked()) == 1


def test_a_voice_that_costs_money_is_not_asked_when_the_count_cannot_be_kept(studio):
    s = studio
    (s.folder / "speech").write_text("a file where the folder should be")
    s.voices(narrator=s.narrator(paid=True))
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Hello.")
    assert s.own.said == ["Hello."] and not s.asked()
    assert "count of characters cannot be written" in s.talk.row(SPEAKING).status


def test_the_library_warns_past_its_size_deletes_nothing_and_still_keeps_what_was_paid(studio):
    s = studio
    s.library.max_bytes = 2000  # one recording is 1644 bytes
    s.voices(free=s.narrator(title="Free"), paid=s.narrator(title="Paid", paid=True))
    s.talk.choose(SPEAKING, ON)

    def say(voice, text):
        s.talk.set_voice(voice)
        n = len(s.player.played)
        s.talk.callout("Shown", text)
        s.until(lambda: len(s.player.played) > n)
        return s.player.played[-1][0]

    kept = say("free", "One.")
    assert not s.library.warning()
    spare = say("free", "Two.")
    assert spare.is_file() and spare.parent != kept.parent  # played, and gone with the app
    paid = say("paid", "Three.")
    assert (
        kept.is_file() and paid.parent == kept.parent and "None was deleted" in s.library.warning()
    )
    assert len(s.library.all()) == 2
    assert s.library.delete_free() == 1 and paid.is_file() and not kept.exists()
    s.talk.close()
    assert not spare.exists()


def test_an_index_cut_off_by_a_crash_still_gives_the_rest(studio):
    s = studio
    voice = read_voices({"n": s.narrator()})["n"]
    s.library.add("One.", voice, wav(), "wav", 1)
    with (s.folder / "speech/index.jsonl").open("a") as f:
        f.write('{"key": "half')
    assert Recordings(s.folder / "speech").find("One.", voice)


# ---- a server --------------------
@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - the base class's name
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.asked.append((self.path, body))
            if self.path == "/dev/captioned_speech":
                self.say_when(body)
                return
            if body["input"].startswith("Broken"):
                self.send_error(503, "no model loaded")
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.end_headers()
            self.wfile.write(wav())

        def say_when(self, body):
            if self.server.words is None:
                self.send_error(404)
                return
            audio = base64.b64encode(wav()).decode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"audio": audio, "timestamps": self.server.words}).encode())

        def log_message(self, *_):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    http.asked, http.words = [], None  # words: it also says when each is said
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield http
    http.shutdown()
    http.server_close()


def test_a_server_is_asked_the_openai_way(studio, server):
    s = studio
    url = f"http://127.0.0.1:{server.server_port}"
    table = {"kind": "http", "url": url, "voice": "one", "settings": {"model": "small"}}
    s.voices(workshop=table | {"title": "Workshop", "remote": False})
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("From the **screen**")
    s.until(lambda: s.player.played)
    body = {"model": "small", "input": "From the screen", "response_format": "wav", "voice": "one"}
    timed = ("/dev/captioned_speech", body | {"stream": False})  # unknown there: asked once
    assert server.asked == [timed, ("/v1/audio/speech", body)]
    s.talk.callout("Broken")
    s.until(lambda: s.own.said)
    assert "Workshop failed: answered 503 no model loaded" in s.talk.row(SPEAKING).status


def test_a_server_that_is_not_there(studio, server):
    s = studio
    port = server.server_port
    server.shutdown()
    server.server_close()
    s.voices(workshop={"kind": "http", "url": f"http://127.0.0.1:{port}"})
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("Shown", "Hello.")
    s.until(lambda: s.own.said)
    assert "workshop failed: does not answer" in s.talk.row(SPEAKING).status


# ---- two tiers --------------------
@pytest.fixture
def talk():
    t = Talk(FakeVoice(), FakeRecogniser())
    t.choose(SPEAKING, ON)
    return t


def test_the_summary_is_read_then_the_rest_on_request_and_stopped_again(talk):
    said = talk.voice.said
    talk.callout("Shown", "Summary.", "The rest.", "Is it?")
    assert said == ["Summary."] and talk.more_now() == MORE
    talk.voice.done("")
    assert (
        said == ["Summary."] and talk.row(SPEAKING).activity == IDLE
    )  # the question is shown only
    talk.more()
    assert said[-1] == "The rest." and talk.more_now() == STOP_READING
    talk.more()
    assert talk.row(SPEAKING).activity == IDLE and talk.more_now() == MORE
    talk.more()
    talk.voice.done("")
    assert len(said) == 3 and talk.more_now() == MORE
    talk.callout_gone()
    assert talk.more_now() == ""


def test_asked_for_during_the_summary_the_rest_follows_it(talk):
    talk.callout("Shown", "Summary.", "The rest.")
    talk.more()
    assert talk.voice.said == ["Summary."] and talk.more_now() == STOP_READING
    talk.voice.done("")
    assert talk.voice.said == ["Summary.", "The rest."]


def test_all_reads_both_and_a_question_only_with_its_switch(talk):
    talk.set_detail(ALL)
    talk.set_questions(True)
    talk.callout("Shown", "Summary.", "The rest.", "Is it `x`?")
    for _ in range(3):
        talk.voice.done("")
    assert talk.voice.said == ["Summary.", "The rest.", "Is it x?"]


def test_there_is_no_more_without_a_rest_with_speaking_off_or_without_a_voice(talk):
    talk.callout("Shown", "Summary.")
    assert talk.more_now() == ""
    talk.callout("Shown", "Summary.", "The rest.")
    talk.choose(SPEAKING, OFF)
    assert talk.more_now() == ""
    talk.more()
    assert talk.voice.said == ["Summary."] * 2
    talk.choose(SPEAKING, ON)
    talk.voice.why = "gone"
    assert talk.more_now() == ""


def test_once_offers_the_rest_of_its_callout_too(talk):
    talk.choose(SPEAKING, ONCE)
    talk.callout("Shown", "Summary.", "The rest.")
    talk.voice.done("")
    assert talk.row(SPEAKING).choice == OFF and talk.more_now() == MORE
    talk.more()
    assert talk.voice.said == ["Summary.", "The rest."]
    talk.callout("Next", "Not said.", "Nor this.")
    assert len(talk.voice.said) == 2 and talk.more_now() == ""


def test_cut_off_by_the_person_speaking_both_are_read_again(talk):
    talk.choose(LISTENING, ON)
    talk.callout("Shown", "Summary.", "The rest.")
    talk.more()
    talk.recogniser.ears.hearing()
    talk.recogniser.ears.heard("")
    talk.voice.done("")
    assert talk.voice.said == ["Summary.", "Summary.", "The rest."]


def test_the_rest_is_made_ahead_only_by_a_voice_that_costs_nothing(studio):
    s = studio
    s.talk.choose(SPEAKING, ON)
    s.voices(dear=s.narrator(paid=True), free=s.narrator())
    s.talk.callout("Shown", "One.", "The rest of one.")
    s.until(lambda: s.player.played)
    s.player.done("")
    s.settle()
    assert s.asked() == ["One."]
    s.talk.more()
    s.until(lambda: "The rest of one." in s.asked())
    s.talk.set_voice("free")
    s.talk.callout("Shown", "Two.", "The rest of two.")
    s.until(lambda: "The rest of two." in s.asked())


def test_the_guide_takes_both_tiers_and_a_question_apart():
    display = FakeDisplay()
    guide = Guide(display)
    guide.talk.voice = FakeVoice()
    guide.talk.choose(SPEAKING, ON)
    guide.start("Lenses", "why", "Shall I?", spoken_more="It takes a minute.")
    display.answer("choice", "Start")
    guide.ask("Here is why.", question="Do you see it?", spoken="Why.", spoken_more="Because.")
    assert display.said[-1][0] == "Here is why." and display.question == "Do you see it?"
    guide.talk.more()
    guide.talk.voice.done("")
    assert guide.talk.voice.said[-2:] == ["Why.", "Because."]
    display.answer("choice", "Next")
    guide.ask(question="Only this?")
    assert guide.talk.voice.said[-1] == "Because." and guide.talk.row(SPEAKING).activity == IDLE
    display.answer("choice", "Next")
    with pytest.raises(GuideError, match="give both"):
        guide.point(text="x", spoken_more="y")
    with pytest.raises(GuideError, match="spoken goes with a text"):
        guide.ask(question="Only this?", spoken="y")
    with pytest.raises(GuideError, match="text: empty"):
        guide.ask()


# ---- comparing --------------------
def test_the_last_line_in_another_voice_and_which_one_was_better(studio):
    s = studio
    s.voices(narrator=s.narrator())
    s.talk.set_voice("computer")
    s.talk.choose(SPEAKING, ONCE)
    s.talk.say_again("narrator")  # nothing was said yet
    s.talk.callout("Shown", "Hello.")
    s.own.done("")
    assert s.talk.prefer() == ""
    s.talk.say_again("narrator")  # Speaking is off again: the person asked for it
    s.until(lambda: s.player.played)
    assert s.talk.pair == ("computer", "narrator")
    assert s.talk.prefer() == "Narrator" and s.talk.pair is None and s.talk.prefer() == ""
    (entry,) = [json.loads(x) for x in s.preferences.path.read_text().splitlines()]
    logged = json.loads(s.log.path.read_text().splitlines()[0])
    assert entry["key"] == logged["key"] and entry["time"]
    assert (entry["voices"], entry["choice"]) == (["computer", "narrator"], "narrator")
    s.talk.say_again("computer")
    assert s.talk.pair == ("narrator", "computer")
    s.talk.callout("Shown", "Another line.")  # Speaking is off
    assert s.talk.row(SPEAKING).activity == IDLE


# ---- the pace, the player, the settings --------------------
def test_the_old_speed_is_a_pace_and_back():
    assert all(rate_of(pace_of(r)) == r for r in range(-100, 101))
    assert [pace_of(r) for r in (-100, 0, 30, 100)] == [0.5, 1, 1.3, 2]


def test_one_pace_for_this_computers_voice_too(talk):
    talk.voice.rate = 0
    talk.set_pace(1.3)
    talk.callout("Hello.")
    assert talk.voice.rate == 30
    talk.set_pace(9)
    assert talk.speaker.pace == 2


def test_how_the_person_listens_is_remembered(talk):
    talk.set_pace(1.25)
    talk.set_detail(ALL)
    talk.set_questions(True)
    talk.set_voice("narrator")
    again = Talk(FakeVoice())
    again.restore(json.loads(json.dumps(talk.remembered())))
    assert again.remembered() == talk.remembered()
    again.restore({"pace": "fast", "detail": 7, "voice": None})
    assert (again.speaker.pace, again.detail) == (1.25, ALL)


@pytest.fixture
def programs(monkeypatch):
    there = set()
    monkeypatch.setattr(
        "graphkit_core.talk.players.shutil.which", lambda p: f"/bin/{p}" if p in there else None
    )
    return there


def test_the_player_that_is_there_plays_without_changing_the_pitch(programs, tmp_path):
    player, path, spare = FoundPlayer(None), tmp_path / "a.wav", tmp_path / "spare.wav"
    assert "no program to play" in player.available()
    programs.add("pw-play")
    assert not player.available() and player.steps(path, 1.5, spare) == [["pw-play", str(path)]]
    assert "own pace" in player.note(1.5) and not player.note(1.0)
    programs.add("ffmpeg")
    first, second = player.steps(path, 1.5, spare)
    assert first[0] == "ffmpeg" and "atempo=1.500" in first and second == ["pw-play", str(spare)]
    assert not player.note(1.5) and len(player.steps(path, 1.0, spare)) == 1
    programs.add("ffplay")
    ((program, *words),) = player.steps(path, 0.5, spare)
    assert program == "ffplay" and "atempo=0.500" in words and words[-1] == f"file:{path}"


@pytest.mark.skipif(os.name != "posix", reason="a script as the player")
def test_playing_holds_up_nothing_and_stops_at_once(programs, tmp_path, monkeypatch):
    (tmp_path / "pw-play").write_text(
        f"#!/bin/sh\necho started >> {tmp_path}/ran\n[ -s $1 ] || {{ echo no file >&2; exit 1; }}\n"
        "exec sleep 20\n"
    )
    (tmp_path / "pw-play").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    programs.add("pw-play")
    timers, ended = [], []
    player = FoundPlayer(lambda seconds, call: timers.append(call))
    sound = tmp_path / "a.wav"
    sound.write_bytes(wav())
    began = time.monotonic()
    player.play(sound, 1.0, ended.append)
    assert time.monotonic() - began < 0.1
    playing = player._playing
    while not (tmp_path / "ran").exists():
        time.sleep(0.01)
    player.stop()
    playing.join(2)
    assert not playing.is_alive()
    timers.pop()()
    assert not ended and not timers  # stopped, not ended
    player.play(tmp_path / "missing.wav", 1.0, ended.append)
    while not ended:
        timers.pop()()
        time.sleep(0.01)
    assert ended == ["could not be played: pw-play: no file"]


def test_voices_in_the_settings_file_are_kept_as_written_with_what_is_not_known(tmp_path):
    settings_path().write_text(
        "from_the_future = 3\n"
        'voice_order = ["narrator", "nobody"]\n'
        "[claude]\nmood = 'calm'\n"
        "[voices.narrator]\nkind = 'command'\ncommand = ['say-it']\nsparkle = true\n"
        "[voices.odd]\nkind = 'http'\nurl = 'ftp://x'\n"
        "[voices.computer]\nkind = 'command'\ncommand = ['x']\n"
    )
    s = load_settings()
    assert s.voices_in_order() == ("narrator",) and s.voices["narrator"].unknown == ["sparkle"]
    assert "url" in s.voices["odd"].problem and "another name" in s.voices["computer"].problem
    save_settings(s)
    assert load_settings() == s
    text = settings_path().read_text()
    assert "from_the_future" in text and "sparkle" in text and "mood" in text and "nobody" in text
    assert Settings(author="Ada").with_hand_written().voices == s.voices
    assert Settings(voices=s.voices).voices_in_order() == ("narrator", "odd")


# ---- many lines made ahead (D49) --------------------
def test_the_lines_of_a_script_are_prepared_once_and_then_wait_for_nothing(studio):
    s = studio
    s.voices(narrator=s.narrator(remote=True, paid=True))
    shown = [(f"Shown {n}", f"Said {n}.", f"The rest {n}.", "Why?") for n in range(4)]
    lines = [x for words in shown for x in s.talk.lines(*words)]
    told = []
    ahead = Ahead(
        s.speaker, lines, lambda _s, call: s.timers.append(call), lambda a: told.append(a.says)
    )
    assert ahead.paid() == sum(len(x.text) for x in lines) and not s.asked()  # only on request
    ahead.start()
    assert sum(not m.ended.is_set() for m in s.speaker._making.values()) <= 2  # one stays free
    s.until(lambda: ahead.done)
    assert sorted(s.asked()) == sorted(x.text for x in lines) and len(lines) == 8
    assert (
        told[0] == "Preparing the voice: 0 of 8 lines" and "8 of 8 lines are recorded" in told[-1]
    )
    again = Ahead(s.speaker, lines, None)
    again.start()
    assert again.done and not again.paid() and len(s.asked()) == 8
    s.talk.choose(SPEAKING, ON)
    s.talk.callout(*shown[2])
    assert s.player.played and not s.own.said  # at once


def test_what_a_voice_may_not_have_or_cannot_say_is_left_to_the_own_voice(studio):
    s = studio
    s.voices(narrator=s.narrator(remote=True))
    lines = [
        *s.talk.lines("Only **shown**"),
        *s.talk.lines("x", "Broken line."),
        Line("Fine.", True),
    ]
    ahead = Ahead(s.speaker, lines, lambda _s, call: s.timers.append(call))
    ahead.start()
    s.until(lambda: ahead.done)
    assert sorted(s.asked()) == ["Broken line.", "Fine."]  # each once, and no text not for the ear
    assert "1 of 3" in ahead.says and "own voice says the other 2" in ahead.says
    s.voices()
    alone = Ahead(s.speaker, lines, None)
    alone.start()
    assert alone.done and "nothing has to be prepared" in alone.says
