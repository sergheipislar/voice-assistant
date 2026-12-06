"""The Windows delivery worker with the real keys module, pasting and pressing keys in a Tkinter window of the
test's own in the desktop session (AD-5)."""

import ctypes
import queue
import sys
import threading
import time
import tkinter
from collections.abc import Callable, Iterator

import pytest

from assistant.core.messages import Delivered, DeliveryFailed, FocusedWindow, InboxMessage, WindowChanged

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from windows_desktop import needs_desktop

from assistant.adapters.windows import delivery as delivery_module
from assistant.adapters.windows.delivery import WindowsDelivery, read_foreground_window
from assistant.adapters.windows.keys import press_key

SECONDS_TO_WAIT = 5.0
ERROR_ACCESS_DENIED = 5
VK_SHIFT = 0x10


@pytest.fixture
def delivery(inbox: queue.Queue[InboxMessage]) -> WindowsDelivery:
    windows_delivery = WindowsDelivery(inbox)
    delivery_thread = threading.Thread(target=windows_delivery.run_forever, name="delivery", daemon=True)
    delivery_thread.start()
    return windows_delivery


@pytest.fixture
def entry_window() -> Iterator[tuple[tkinter.Tk, tkinter.Entry]]:
    """A window with a text field, which has the keyboard focus."""
    root = tkinter.Tk()
    entry = tkinter.Entry(root)
    entry.pack()
    root.update()
    # Windows lets a program take the focus only just after an input event, so a Shift press comes first.
    # Not Alt: Alt alone puts the window in menu mode, and the next update() never returns.
    press_key(VK_SHIFT, 1)
    root.focus_force()
    entry.focus_set()
    root.update()
    assert read_foreground_window() == int(root.wm_frame(), 16)
    yield root, entry
    root.destroy()


def pump_until(root: tkinter.Tk, is_done: Callable[[], bool]) -> None:
    """Lets Tkinter handle the pressed keys until `is_done`, for at most a few seconds."""
    deadline = time.monotonic() + SECONDS_TO_WAIT
    while not is_done() and time.monotonic() < deadline:
        root.update()


@pytest.mark.parametrize("window", [pytest.param(None, id="no-window-at-stop"), pytest.param(1, id="another-window")])
def test_a_window_without_the_focus_gets_window_changed(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], window: object
) -> None:
    delivery.deliver(1, window, "hello")

    assert inbox.get(timeout=SECONDS_TO_WAIT) == WindowChanged(1)


@pytest.mark.parametrize(
    "act_in_window",
    [
        pytest.param(lambda delivery, window: delivery.erase(1, window, 3), id="backspace"),
        pytest.param(lambda delivery, window: delivery.press_enter(1, window), id="enter"),
    ],
)
def test_backspace_and_enter_in_a_window_without_the_focus_get_window_changed(
    delivery: WindowsDelivery,
    inbox: queue.Queue[InboxMessage],
    monkeypatch: pytest.MonkeyPatch,
    act_in_window: Callable[[WindowsDelivery, object], None],
) -> None:
    monkeypatch.setattr(delivery_module, "read_foreground_window", lambda: 42)

    act_in_window(delivery, 41)

    assert inbox.get(timeout=SECONDS_TO_WAIT) == WindowChanged(1)


def test_paste_refused_gives_delivery_failed_with_the_windows_reason_only(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_paste(text: str) -> None:
        raise ctypes.WinError(ERROR_ACCESS_DENIED)

    monkeypatch.setattr(delivery_module, "read_foreground_window", lambda: 42)
    monkeypatch.setattr(delivery_module, "paste", refuse_paste)

    delivery.deliver(1, 42, "secret text")

    reason = f"Windows refused the key presses: {ctypes.FormatError(ERROR_ACCESS_DENIED)}"
    assert inbox.get(timeout=SECONDS_TO_WAIT) == DeliveryFailed(1, reason)


def test_the_focused_window_is_read_at_once(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(delivery_module, "read_foreground_window", lambda: 42)

    delivery.read_focused_window(7)

    assert inbox.get_nowait() == FocusedWindow(7, 42)


def test_copies_and_pastes_run_in_job_order(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    done_jobs: list[str] = []
    monkeypatch.setattr(delivery_module, "read_foreground_window", lambda: 42)
    monkeypatch.setattr(delivery_module, "paste", lambda text: done_jobs.append(f"pasted {text}"))
    monkeypatch.setattr(delivery_module, "put_on_clipboard", lambda text: done_jobs.append(f"copied {text}"))

    delivery.deliver(1, 42, "one")
    delivery.copy("two")
    delivery.deliver(2, 42, "three")

    assert inbox.get(timeout=SECONDS_TO_WAIT) == Delivered(1)
    assert inbox.get(timeout=SECONDS_TO_WAIT) == Delivered(2)
    assert done_jobs == ["pasted one", "copied two", "pasted three"]


def test_a_refused_copy_leaves_the_worker_running(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_copy(text: str) -> None:
        raise ctypes.WinError(ERROR_ACCESS_DENIED)

    monkeypatch.setattr(delivery_module, "read_foreground_window", lambda: 42)
    monkeypatch.setattr(delivery_module, "paste", lambda text: None)
    monkeypatch.setattr(delivery_module, "put_on_clipboard", refuse_copy)

    delivery.copy("text")
    delivery.deliver(1, 42, "more")

    assert inbox.get(timeout=SECONDS_TO_WAIT) == Delivered(1)


@needs_desktop
def test_romanian_and_cyrillic_are_pasted_exactly_with_line_breaks_as_spaces(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], entry_window: tuple[tkinter.Tk, tkinter.Entry]
) -> None:
    root, entry = entry_window

    delivery.deliver(1, read_foreground_window(), "ș ț ă привет\nok")
    pump_until(root, lambda: entry.get() == "ș ț ă привет ok")

    assert entry.get() == "ș ț ă привет ok"
    assert inbox.get(timeout=SECONDS_TO_WAIT) == Delivered(1)


@needs_desktop
def test_backspace_erases_in_the_focused_window(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], entry_window: tuple[tkinter.Tk, tkinter.Entry]
) -> None:
    root, entry = entry_window
    entry.insert(0, "abc")

    delivery.erase(1, read_foreground_window(), 2)
    pump_until(root, lambda: entry.get() == "a")

    assert entry.get() == "a"
    assert inbox.get(timeout=SECONDS_TO_WAIT) == Delivered(1)


@needs_desktop
def test_enter_reaches_the_focused_window(
    delivery: WindowsDelivery, inbox: queue.Queue[InboxMessage], entry_window: tuple[tkinter.Tk, tkinter.Entry]
) -> None:
    root, entry = entry_window
    enter_presses: list[tkinter.Event[tkinter.Entry]] = []
    entry.bind("<Return>", enter_presses.append)

    delivery.press_enter(1, read_foreground_window())
    pump_until(root, lambda: len(enter_presses) == 1)

    assert len(enter_presses) == 1
    assert inbox.get(timeout=SECONDS_TO_WAIT) == Delivered(1)
