"""The local sources config: parsing, credentials from a command, refusals."""

import sys
from pathlib import Path

import pytest

import graphkit_core
from graphkit_core.source_config import (
    ConfigError,
    Start,
    command_auth,
    home_of,
    load_config,
    registry,
    start_of,
)

CONFIG = """
[sources.codegraph]
uri = "bolt://localhost:1"
preset = "codegraph"
auth_command = "echo NEO4J_AUTH=neo4j/s3cret"
start = { query = "class_callers", name = "PartDesign::FeatureExtrude" }
"""


def write(tmp_path, text):
    p = tmp_path / "sources.toml"
    p.write_text(text)
    return p


def test_missing_config_means_builtins_only(tmp_path):
    assert list(registry(tmp_path / "absent.toml")) == ["demo"]


def test_neo4j_entry_and_start(tmp_path):
    entries = load_config(write(tmp_path, CONFIG))
    assert entries["codegraph"].start == Start(
        (), "class_callers", {"name": "PartDesign::FeatureExtrude"}
    )
    assert list(registry(write(tmp_path, CONFIG))) == ["demo", "codegraph"]


def test_a_source_can_start_with_a_perspective():
    start = start_of({"start": {"perspective": "~/views/top.toml", "split_qt": True}})
    assert start == Start((), None, {"split_qt": True}, Path.home() / "views/top.toml")
    with pytest.raises(ConfigError, match="not two"):
        start_of({"start": {"perspective": "a.toml", "query": "overview"}})


@pytest.mark.parametrize(
    "printed,user,expected",
    [
        ("NEO4J_AUTH=neo4j/s3cret", None, ("neo4j", "s3cret")),
        ("neo4j/pa=ss", None, ("neo4j", "pa=ss")),
        ("s3cret", "reader", ("reader", "s3cret")),
    ],
)
def test_command_auth(printed, user, expected):
    cmd = f"{sys.executable} -c 'print(\"{printed}\")'"
    assert command_auth(cmd, user)() == expected


def test_passwords_in_the_config_are_refused(tmp_path):
    with pytest.raises(ConfigError, match="no passwords"):
        load_config(write(tmp_path, CONFIG + 'password = "x"\n'))
    with pytest.raises(ConfigError, match="missing uri"):
        load_config(write(tmp_path, '[sources.x]\npreset = "codegraph"\nauth_command = "true"\n'))


MOVIES = Path(graphkit_core.__file__).resolve().parents[2] / "examples/mappings/movies.toml"


def test_mapping_file_and_write_flag(tmp_path):
    text = CONFIG.replace('preset = "codegraph"', f'mapping = "{MOVIES}"\nwrite = true')
    src = load_config(write(tmp_path, text))["codegraph"].factory()  # connects lazily
    try:
        assert src.mapping.name == "movies" and src.writable
        assert src.describe().can_edit("Person", "born")
    finally:
        src.close()
    ro = load_config(write(tmp_path, CONFIG))["codegraph"].factory()
    assert not ro.writable
    ro.close()


BAD = {
    "neither": (CONFIG.replace('preset = "codegraph"\n', ""), "either preset or mapping"),
    "both": (CONFIG + 'mapping = "m.toml"\n', "either preset or mapping"),
    "write-type": (CONFIG + 'write = "yes"\n', "write is true or false"),
}


@pytest.mark.parametrize("case", BAD)
def test_config_refusals(tmp_path, case):
    text, message = BAD[case]
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text))


HAL = """\
loadrt motmod servo_period_nsec=1000000 num_joints=1
loadrt pid count=1
addf motion-controller servo-thread
addf pid.0.do-pid-calcs servo-thread
net x-cmd joint.0.motor-pos-cmd => pid.0.command
"""


HAL_BAD = {
    "neither": ('kind = "hal"\n', "either ini or files"),
    "both": ('kind = "hal"\nini = "a.ini"\nfiles = ["a.hal"]\n', "either ini or files"),
    "files-type": ('kind = "hal"\nfiles = "a.hal"\n', "files is a list"),
    "unknown-key": ('kind = "hal"\nini = "a.ini"\nuri = "x"\n', "unknown keys"),
    "unknown-kind": ('kind = "sqlite"\n', "unknown kind 'sqlite'"),
}


def test_query_defaults_choose_the_project(tmp_path):
    text = CONFIG + 'query_defaults = { project = "openscad" }\n'
    src = load_config(write(tmp_path, text))["codegraph"].factory()  # connects lazily
    try:
        assert src.defaults == {"project": "openscad"}
    finally:
        src.close()
    with pytest.raises(ConfigError, match="query_defaults is a table"):
        load_config(write(tmp_path, CONFIG + 'query_defaults = "openscad"\n'))


def test_lenient_lists_kinds_it_cannot_open(tmp_path):
    from graphkit_core import source_config as sc

    cfg = tmp_path / "s.toml"
    cfg.write_text('[sources.mill]\nkind = "nowhere"\n')
    with pytest.raises(sc.ConfigError):
        sc.load_config(cfg)
    entry = sc.load_config(cfg, lenient=True)["mill"]
    assert entry.describe is None
    with pytest.raises(sc.ConfigError, match="unknown kind"):
        entry.factory()


def test_a_source_names_its_guide_scripts(tmp_path):
    entry = load_config(write(tmp_path, CONFIG + 'scripts = "~/scripts"\n'))["codegraph"]
    assert entry.scripts == Path("~/scripts").expanduser() and entry.changes is None
    with pytest.raises(ConfigError, match="scripts is a folder"):
        load_config(write(tmp_path, CONFIG + "scripts = 3\n"))


def test_work_items_go_with_the_default_projects_checkout_or_the_first(tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir(), two.mkdir()
    places = {"a": one, "b": two}
    assert home_of(places) == one
    assert home_of(places, {"project": "b"}) == two
    assert home_of({"a": tmp_path / "gone"}) is None and home_of({}) is None
