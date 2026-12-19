"""Code colouring without Pygments: FreeCAD's own Python may not have it (the addon must start)."""

import subprocess
import sys
import textwrap


def test_code_shows_plain_without_pygments():
    script = textwrap.dedent(
        """
        import sys
        sys.modules["pygments"] = None  # as if it were not installed
        from graphkit_core import syntax_lib
        from graphkit_core.revelation.colours import background, colour_of, highlighter, text_colour
        from graphkit_core.exhibit.page import syntax
        import graphkit_core.exhibit.change_page  # its token table must still load
        assert not syntax_lib.AVAILABLE
        assert highlighter("python").tokens("def f(): pass") == []
        assert colour_of("k") == (None, False) and text_colour() and background()
        rows = syntax(["def f():", "    return 1"], "a.py")
        assert ["".join(v for _, v in r) for r in rows] == ["def f():", "    return 1"]
        print("ok")
        """
    )
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_pygments_is_used_when_present():
    from graphkit_core import syntax_lib
    from graphkit_core.revelation.colours import highlighter

    assert syntax_lib.AVAILABLE
    assert highlighter("python").tokens("def f(): pass")
