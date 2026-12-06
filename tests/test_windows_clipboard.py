"""The Windows clipboard, read back through Tkinter in the desktop session."""

import sys
import tkinter

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from windows_desktop import needs_desktop

from assistant.adapters.windows.clipboard import put_on_clipboard

pytestmark = needs_desktop


def test_copied_text_is_on_the_clipboard_exactly() -> None:
    put_on_clipboard("ș ț ă привет")

    root = tkinter.Tk()
    try:
        assert root.clipboard_get() == "ș ț ă привет"
    finally:
        root.destroy()
