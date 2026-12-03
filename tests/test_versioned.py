"""versioned: the immutable version file convention shared by work items, parts and materials."""

import pytest

from graphkit_core.versioned import (
    is_version_name,
    newest,
    slug,
    unique_id,
    version_re,
    write_exclusive,
    write_new,
)


def test_write_new_never_overwrites(tmp_path):
    a = write_new(tmp_path / "d", 1, "yaml", "a")
    b = write_new(tmp_path / "d", 1, "yaml", "b")
    assert a != b and a.read_text() == "a" and b.read_text() == "b"
    assert version_re("yaml").match(a.name).group(1) == "1"
    assert not version_re("md").match(a.name)
    with pytest.raises(FileExistsError):
        write_exclusive(a, "c")
    assert a.read_text() == "a"


def test_names_ties_ids_and_slugs(tmp_path):
    assert is_version_name("v12-0a9f") and not is_version_name("v12-0a9f.md")
    assert newest([("a", 1), ("b", 2), ("c", 2)], lambda x: x[1]) == [("b", 2), ("c", 2)]
    assert newest([], lambda x: x) == []
    name = unique_id(tmp_path, "2026-12-03-crash-log")
    assert (tmp_path / name).is_dir() and name.startswith("2026-12-03-crash-log-")
    assert slug("Crash in Pad: 'execute()'!") == "crash-in-pad-execute"
    assert slug("!!!", default="material") == "material"
