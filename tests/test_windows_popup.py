"""The pop-up on Windows, in the desktop session: it shows without taking the focus (AD-10), on the monitor that
holds the pointer."""

import ctypes
import queue
import sys
from collections.abc import Iterator
from ctypes import wintypes

import pytest

from assistant.adapters.shared.popup import Popup
from assistant.adapters.shared.supervisor import Supervisor
from assistant.core.events import OutgoingEvent, TextTyped

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from windows_desktop import needs_desktop

from assistant.adapters.windows.delivery import read_foreground_window
from assistant.adapters.windows.popup_window import (
    GWL_EXSTYLE,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    monitor_under_pointer,
    never_take_focus,
    user32,
)

pytestmark = needs_desktop


@pytest.fixture
def popup() -> Iterator[Popup]:
    windows_popup = Popup(Supervisor(), monitor_under_pointer, never_take_focus)
    yield windows_popup
    windows_popup._root.destroy()


def test_making_the_popup_takes_no_focus() -> None:
    focused_before = read_foreground_window()

    windows_popup = Popup(Supervisor(), monitor_under_pointer, never_take_focus)
    try:
        windows_popup._root.update()

        assert read_foreground_window() == focused_before
    finally:
        windows_popup._root.destroy()


def test_the_popup_shows_without_taking_the_focus(popup: Popup) -> None:
    events_queue: queue.Queue[OutgoingEvent] = queue.Queue()
    popup.listen(events_queue, "bottom")
    focused_before = read_foreground_window()

    events_queue.put(TextTyped("hello"))
    popup.show_waiting_events()
    popup._root.update()

    assert popup._root.winfo_viewable()
    assert read_foreground_window() == focused_before
    extended_style = user32.GetWindowLongW(int(popup._root.wm_frame(), 16), GWL_EXSTYLE)
    assert extended_style & WS_EX_NOACTIVATE
    assert extended_style & WS_EX_TOOLWINDOW


def test_the_monitor_under_the_pointer_holds_the_pointer() -> None:
    pointer = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pointer))

    monitor = monitor_under_pointer()

    assert monitor.x <= pointer.x < monitor.x + monitor.width
    assert monitor.y <= pointer.y < monitor.y + monitor.height
