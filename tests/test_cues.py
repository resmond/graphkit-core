"""Cues (D53): which words they stand at, when those are said, and what stops them."""

import pytest
from test_guide import FakeDisplay, result
from test_voices import server, studio  # noqa: F401 - fixtures

from graphkit_core.cues import READING, REST, Cue, CueError, placed, read_cues
from graphkit_core.guide import Guide, GuideError, Target, guide_tools
from graphkit_core.sequence.script import ScriptError, read_script
from graphkit_core.talk import OFF, ON, SPEAKING
from graphkit_core.talk.timing import Stretch, by_word, moments, read_words, seconds_of, stretches

SAID = "This is Part. Two others build on it, and Design uses Part the most."
MORE = "It rests on Gui, Base and App."
CUES = [
    {"say": "Two others", "show": ["node:a", "node:b"], "links": True},
    {"say": "Design", "show": ["node:a"]},
    {"say": "app", "show": ["node:c"]},
]


# ---- the words --------------------
def test_a_phrase_must_be_spoken():
    made = read_cues(CUES, SAID, MORE)
    assert made[0] == Cue("Two others", ("node:a", "node:b"), True) and not made[1].links
    with pytest.raises(CueError, match="'Two other' does not stand in"):  # half a word
        read_cues([CUES[0] | {"say": "Two other"}], SAID, MORE)


@pytest.mark.parametrize(
    "wrong, why",
    [
        ({"say": "Part"}, "a list of 1 to"),
        ({"say": "...", "show": ["node:a"]}, "say is a phrase"),
        ({"say": "Part", "show": ["review.page"]}, "only nodes"),
        ({"say": "Part", "show": ["node:a"], "colour": "red"}, "colour is not known"),
        ({"say": "Part", "show": ["node:a"], "links": 1}, "links is true or false"),
        ("Part", "each is"),
    ],
)
def test_a_cue_that_is_written_wrong_says_so(wrong, why):
    with pytest.raises(CueError, match=why):
        read_cues([wrong], SAID)


def test_the_same_words_twice_are_looked_for_in_order():
    first, then = Cue("Part", ("node:a",)), Cue("Part", ("node:b",))
    assert placed([first, then], [SAID, MORE]) == [
        [(SAID.index("Part"), first), (SAID.rindex("Part"), then)],
        [],
    ]


# ---- when they are said --------------------
def test_the_times_of_the_words_are_used_where_the_voice_tells_them():
    words = read_words(
        [
            {"word": "It", "start_time": -0.02, "end_time": 0.2},
            {"word": "has", "start_time": 0.2, "end_time": 0.5},
            {"word": "eight", "start_time": 0.5, "end_time": 1.0},  # said so, written 8
            {"word": "files", "start_time": 1.5, "end_time": 2.0},
            {"word": ".", "start_time": 2.0, "end_time": 2.2},
        ]
    )
    text = "It has 8 files."
    at = moments(text, words, 9.0, pace=2.0)
    assert (at(0), at(3), at(text.index("files"))) == (0.0, 0.1, 0.75)
    assert 0.1 < at(text.index("8")) < 0.75  # between its neighbours
    assert at(len(text)) == 1.1


def test_without_them_the_share_of_characters_before_counts():
    text = "x" * 100
    assert moments(text, length=20.0)(25) == 5.0
    assert moments(text, length=20.0, pace=2.0)(25) == 2.5
    assert 1 < moments(text)(25) < 3  # the length is not known either
    assert read_words([{"word": "x"}]) == read_words(None) == read_words([["x", "y", 1]]) == ()


def test_the_length_of_a_recording(studio, tmp_path):  # noqa: F811
    assert seconds_of(studio.folder / "sound.wav") == 0.1
    frame = bytes([0xFF, 0xFB, 0x90, 0x64])  # 128 kbit/s
    mp3 = tmp_path / "a.mp3"
    mp3.write_bytes(b"ID3\x04\0\0\0\0\0\x0a" + b"\0" * 10 + frame + b"\0" * 15996)
    assert seconds_of(mp3) == 1.0
    (tmp_path / "b").write_bytes(b"neither")
    assert seconds_of(tmp_path / "b") == seconds_of(tmp_path / "none") == 0.0


def test_a_recording_keeps_when_its_words_are_said(studio, server):  # noqa: F811
    s = studio
    server.words = [{"word": "One", "start_time": 0.1, "end_time": 0.4}]
    s.voices(workshop={"kind": "http", "url": f"http://127.0.0.1:{server.server_port}"})
    s.talk.choose(SPEAKING, ON)
    s.talk.callout("One.", "One.")
    s.until(lambda: s.player.played)
    assert [path for path, _ in server.asked] == ["/dev/captioned_speech"]
    voice = s.speaker.voices["workshop"]
    again = type(s.library)(s.library.folder)
    assert again.find("One.", voice).words == (("One", 0.1, 0.4),)


# ---- in a guide --------------------
class Shown(FakeDisplay):
    def __init__(self):
        super().__init__()
        self.cued, self.now = [], 0.0
        for name in "abcp":
            self.all[f"node:{name}"] = Target(f"node:{name}", name, "node", True)

    def pass_(self, seconds):
        """Time goes by."""
        end = self.now + seconds
        while due := [t for t in self.timers if t[0] <= end and len(t) == 3]:
            first = min(due, key=lambda t: t[0])
            self.timers.remove(first)
            self.now = first[0]
            first[1]()
        self.now = end

    def after(self, seconds, call):
        entry = [self.now + seconds, call, True]
        self.timers.append(entry)
        return lambda: entry in self.timers and self.timers.remove(entry)


class Voice:
    name, settings, why = "fake", {}, ""

    def available(self):
        return self.why

    def speak(self, text, done):
        self.text, self.done = text, done

    def stop(self):
        pass


@pytest.fixture
def shown():
    return Shown()


@pytest.fixture
def guide(shown):
    g = Guide(shown)
    g.talk.voice = Voice()
    g.start("The modules")
    shown.answer("choice", "Start")
    return g


def ask(guide, cues=CUES):
    return guide.ask("Shown.", "node:p", spoken=SAID, spoken_more=MORE, cues=cues, wait=200)


def test_the_call_is_refused_when_a_phrase_or_a_node_is_not_there(guide):
    with pytest.raises(GuideError, match="'Nobody'"):
        ask(guide, [{"say": "Nobody", "show": ["node:a"]}])
    with pytest.raises(GuideError, match="'Design': no target 'node:z'"):
        ask(guide, [{"say": "Design", "show": ["node:z"]}])
    with pytest.raises(GuideError, match="'Part'"):  # nothing is spoken
        guide.point("node:p", "Part", cues=[{"say": "Part", "show": ["node:a"]}])
    assert not guide.asking


def test_they_come_as_they_are_said_and_go_with_the_callout(guide, shown):
    guide.talk.choose(SPEAKING, ON)
    ask(guide)
    assert shown.keep == ("node:a", "node:b", "node:c") and shown.cued == []
    shown.pass_(0.5)
    assert shown.cued == []
    shown.pass_(1.0)
    assert shown.cued == ["Two others"]
    shown.pass_(3.0)
    assert shown.cued == ["Two others", "Design"]
    guide.talk.voice.done("")
    shown.pass_(60)
    assert shown.cued == ["Two others", "Design"]  # the rest was not asked for
    guide.talk.more()
    shown.pass_(60)
    assert shown.cued == ["Two others", "Design", "app"]
    shown.answer("choice", "Next")
    assert shown.cued == [] and guide.talk.cues.begun == ()


def test_stopped_speech_stops_them_and_what_is_lit_stays(guide, shown):
    guide.talk.choose(SPEAKING, ON)
    ask(guide)
    shown.pass_(1.5)
    guide.talk.choose(SPEAKING, OFF)
    shown.pass_(60)
    assert shown.cued == ["Two others"]
    guide.stop()
    assert shown.cued == []


def test_a_voice_that_is_faster_than_expected(guide, shown):
    guide.talk.choose(SPEAKING, ON)
    ask(guide)
    guide.talk.voice.done("")
    assert shown.cued == ["Two others", "Design"]


@pytest.mark.parametrize("why", ["", "it is broken"])
def test_without_speech_they_run_at_reading_pace(guide, shown, why):
    if why:
        guide.talk.voice.why = why
        guide.talk.choose(SPEAKING, ON)
    ask(guide)
    shown.pass_(SAID.index("Two") / READING + 0.01)
    assert shown.cued == ["Two others"]
    shown.pass_((len(SAID) - SAID.index("Two") + MORE.index("App")) / READING + REST)
    assert shown.cued == ["Two others", "Design", "app"]


def test_the_tools_take_them(guide, shown):
    tools = {t.name: t for t in guide_tools(guide)}
    for name in ("guide_point", "guide_ask"):
        assert "cues" in tools[name].schema["properties"]
    later = tools["guide_point"].handler(target="node:p", text="x", spoken=SAID, cues=CUES[:2])
    assert result(later) == ({"at": "node:p"}, False)
    shown.pass_(60)
    assert shown.cued == ["Two others", "Design"]


# ---- in a script --------------------
SCRIPT = """
kind = "guide script"
title = "Modules"
[[step]]
name = "part"
title = "Part"
target = "node:p"
text = "Part"
spoken = "Two others build on it."
cues = [{ say = "SAY", show = ["node:a"], links = true }]
"""


def test_a_scripts_step_has_them():
    step = read_script(SCRIPT.replace("SAY", "Two others")).steps[0]
    assert step.cues == (Cue("Two others", ("node:a",), True),)
    with pytest.raises(ScriptError, match="step part: cues: 'Three others'"):
        read_script(SCRIPT.replace("SAY", "Three others"))


def test_a_text_is_cut_into_its_words_with_their_times():
    text = "Look at the presenter's, well-lit window. It has 8 files."
    said = "Look at the presenter's , well lit window . It has eight files .".split()
    words = tuple((w, n / 2, n / 2 + 0.4) for n, w in enumerate(said))
    got = stretches(text, words)
    assert [text[s.start : s.end] for s in got] == [
        "Look", "at", "the", "presenter's", "well-lit", "window", "It", "has", "8", "files",
    ]  # fmt: skip
    assert got[0] == Stretch(0, 4, 0.0, 0.4) and (got[4].begins, got[4].ends) == (2.5, 3.5)
    assert got[7].ends <= got[8].begins < got[9].begins  # what was said otherwise is in between
    assert stretches(text, words, pace=2.0)[3].begins == 0.75


def test_without_times_it_is_cut_into_sentences():
    text = 'One is here. "Is it?" The last'
    got = stretches(text, length=6.0)
    assert [text[s.start : s.end] for s in got] == ["One is here.", '"Is it?"', "The last"]
    assert got[0].begins == 0 and got[-1].ends == 6.0
    assert not by_word(text, ()) and stretches("") == ()
