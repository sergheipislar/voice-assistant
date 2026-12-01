"""The Ubuntu clipboard against a private, invisible X server (Xvfb), read as another program would (AD-11)."""

import threading
from collections.abc import Iterator

import pytest
from x_server import needs_x_server, read_selection, run_until_the_x_server_ends, start_xvfb
from Xlib import X, Xatom, display

from assistant.adapters.ubuntu.clipboard import UbuntuClipboard

pytestmark = needs_x_server


@pytest.fixture(scope="module")
def clipboard() -> Iterator[UbuntuClipboard]:
    xvfb, display_name = start_xvfb()
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("DISPLAY", display_name)
            clipboard = UbuntuClipboard()
            clipboard_thread = threading.Thread(
                target=run_until_the_x_server_ends, args=[clipboard.run_forever], name="clipboard", daemon=True
            )
            clipboard_thread.start()
            yield clipboard
    finally:
        xvfb.terminate()
        xvfb.wait()


@pytest.mark.parametrize("selection_name", ["CLIPBOARD", "PRIMARY"])
def test_copied_text_is_pasted_by_another_program(clipboard: UbuntuClipboard, selection_name: str) -> None:
    clipboard.put("Bună")

    assert read_selection(selection_name) == "Bună"


@pytest.mark.parametrize(
    ("target_name", "text"),
    [("UTF8_STRING", "Bună"), ("TEXT", "Bună"), ("STRING", "Café")],
    ids=["utf8-string", "text", "latin-1-string"],
)
def test_each_text_target_gives_the_text(clipboard: UbuntuClipboard, target_name: str, text: str) -> None:
    clipboard.put(text)

    assert read_selection("CLIPBOARD", target_name) == text


def test_targets_lists_the_text_formats(clipboard: UbuntuClipboard) -> None:
    clipboard.put("Bună")

    targets = read_selection("CLIPBOARD", "TARGETS")

    assert isinstance(targets, list)
    assert {"TARGETS", "UTF8_STRING", "TEXT", "STRING"} <= set(targets)


def test_the_text_stays_when_another_program_takes_only_primary(clipboard: UbuntuClipboard) -> None:
    clipboard.put("Bună")
    other_program = display.Display()
    try:
        other_window = other_program.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
        other_window.set_selection_owner(Xatom.PRIMARY, X.CurrentTime)
        # Synced, so the clipboard gets its SelectionClear before the paste request below.
        other_program.sync()

        assert read_selection("CLIPBOARD") == "Bună"
    finally:
        other_program.close()
