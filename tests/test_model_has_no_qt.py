import subprocess
import sys


def test_model_imports_without_qt():
    """The model layer must import in a process where no Qt binding is loaded."""
    code = (
        "import sys, graphkit_core.model; "
        "bad = [m for m in ('PySide6', 'PyQt5', 'PyQt6', 'qtpy', 'Qt') if m in sys.modules]; "
        "sys.exit(1 if bad else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
