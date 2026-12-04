"""The Ubuntu delivery worker against a private, invisible X server (Xvfb), with the real keys and clipboard (AD-11).
Xvfb has no window manager, so the tests set the active window on the root themselves."""

import queue
import subprocess
import threading
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from x_server import SECONDS_TO_WAIT_FOR_X, needs_x_server, read_selection, run_until_the_x_server_ends, start_xvfb
from Xlib import XK, X, Xatom, display

from assistant.adapters.shared.supervisor import Supervisor
from assistant.adapters.ubuntu.clipboard import UbuntuClipboard
from assistant.adapters.ubuntu.delivery import UbuntuDelivery
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.core.messages import Delivered, DeliveryFailed, FocusedWindow, InboxMessage, WindowChanged

pytestmark = needs_x_server


class ActiveWindow:
    """A window on its own connection that has the keyboard focus, is the active window, and records the keys
    pressed in it."""

    def __init__(self) -> None:
        self._display = display.Display()
        root = self._display.screen().root
        window = root.create_window(0, 0, 100, 100, 0, X.CopyFromParent, event_mask=X.KeyPressMask)
        window.map()
        window.set_input_focus(X.RevertToParent, X.CurrentTime)
        self._display.sync()
        self.window_id: int = window.id
        set_active_window([self.window_id])

    def close(self) -> None:
        self._display.close()

    def pressed_keysyms(self) -> list[int]:
        """The keys pressed so far; delivery answers only after xdotool has exited, so they are all in."""
        self._display.sync()
        keysyms: list[int] = []
        while self._display.pending_events() > 0:
            key_event = self._display.next_event()
            if key_event.type != X.KeyPress:
                continue
            shift_level = 1 if key_event.state & X.ShiftMask else 0
            # A key with nothing on its Shift level, such as Insert, gives its plain keysym with Shift held.
            keysym = self._display.keycode_to_keysym(key_event.detail, shift_level)
            keysyms.append(keysym or self._display.keycode_to_keysym(key_event.detail, 0))
        return keysyms

    def typed_text(self) -> str:
        """The text the pressed keys make; Shift adds nothing."""
        characters = [XK.keysym_to_string(keysym) for keysym in self.pressed_keysyms()]
        return "".join(character for character in characters if character is not None)


def set_active_window(active_window_value: list[int] | None) -> None:
    """Sets `_NET_ACTIVE_WINDOW` as a window manager would, or removes it for None."""
    connection = display.Display()
    root = connection.screen().root
    active_window_atom = connection.intern_atom("_NET_ACTIVE_WINDOW")
    if active_window_value is None:
        root.delete_property(active_window_atom)
    else:
        root.change_property(active_window_atom, Xatom.WINDOW, 32, active_window_value)
    # Synced, so the X server has the change before the delivery connection reads it.
    connection.sync()
    connection.close()


@dataclass(frozen=True)
class RunningDelivery:
    delivery: UbuntuDelivery
    keys: UbuntuKeys
    clipboard: UbuntuClipboard
    inbox: queue.Queue[InboxMessage]

    def next_answer(self) -> InboxMessage:
        return self.inbox.get(timeout=SECONDS_TO_WAIT_FOR_X)


@pytest.fixture(scope="module")
def running() -> Iterator[RunningDelivery]:
    xvfb, display_name = start_xvfb()
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("DISPLAY", display_name)
            inbox: queue.Queue[InboxMessage] = queue.Queue()
            keys = UbuntuKeys(inbox, "ctrl+space", Supervisor())
            clipboard = UbuntuClipboard()
            delivery = UbuntuDelivery(inbox, keys, clipboard)
            clipboard_thread = threading.Thread(
                target=run_until_the_x_server_ends, args=[clipboard.run_forever], name="clipboard", daemon=True
            )
            delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
            clipboard_thread.start()
            delivery_thread.start()
            yield RunningDelivery(delivery, keys, clipboard, inbox)
    finally:
        xvfb.terminate()
        xvfb.wait()


@pytest.fixture
def window(running: RunningDelivery) -> Iterator[ActiveWindow]:
    active_window = ActiveWindow()
    yield active_window
    active_window.close()


@pytest.fixture
def copied_texts(running: RunningDelivery, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    texts: list[str] = []
    monkeypatch.setattr(running.clipboard, "put", texts.append)
    return texts


def test_english_is_typed_into_the_window_without_the_clipboard(
    running: RunningDelivery, window: ActiveWindow, copied_texts: list[str]
) -> None:
    running.delivery.deliver(1, window.window_id, "Hello, world.")

    assert running.next_answer() == Delivered(1)
    assert window.typed_text() == "Hello, world."
    assert copied_texts == []


@pytest.mark.parametrize("text", ["Bună ziua, ș ț", "Привет, мир"], ids=["romanian", "russian"])
def test_other_letters_are_pasted_from_the_clipboard(running: RunningDelivery, window: ActiveWindow, text: str) -> None:
    running.delivery.deliver(1, window.window_id, text)

    assert running.next_answer() == Delivered(1)
    assert window.pressed_keysyms() == [XK.XK_Shift_L, XK.XK_Insert]
    assert read_selection("CLIPBOARD") == text


def test_nothing_is_typed_when_the_focus_moved(running: RunningDelivery, window: ActiveWindow) -> None:
    other_window = ActiveWindow()
    try:
        running.delivery.deliver(1, window.window_id, "Hello")

        assert running.next_answer() == WindowChanged(1)
        assert other_window.pressed_keysyms() == []
    finally:
        other_window.close()


@pytest.mark.parametrize("active_window_value", [[0], None], ids=["zero", "no-property"])
def test_no_window_at_stop_matches_no_window_later(
    running: RunningDelivery, window: ActiveWindow, active_window_value: list[int] | None
) -> None:
    set_active_window(active_window_value)

    running.delivery.read_focused_window(1)
    running.delivery.deliver(1, None, "Hello")

    assert running.next_answer() == FocusedWindow(1, None)
    assert running.next_answer() == WindowChanged(1)
    assert window.pressed_keysyms() == []


def test_a_failed_typing_is_reported_and_the_worker_takes_the_next_job(
    running: RunningDelivery, window: ActiveWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_typing(text: str) -> None:
        raise subprocess.CalledProcessError(1, ["xdotool", "type", "--", text])

    monkeypatch.setattr(running.keys, "type_text", fail_typing)
    running.delivery.deliver(1, window.window_id, "Hello")
    assert running.next_answer() == DeliveryFailed(1, "xdotool exited with code 1")

    monkeypatch.undo()
    running.delivery.deliver(2, window.window_id, "Hello")
    assert running.next_answer() == Delivered(2)
    assert window.typed_text() == "Hello"


def test_a_line_break_is_typed_as_a_space(running: RunningDelivery, window: ActiveWindow) -> None:
    running.delivery.deliver(1, window.window_id, "one\ntwo")

    assert running.next_answer() == Delivered(1)
    assert window.typed_text() == "one two"


def test_the_window_is_read_at_once_while_typing_goes_on(
    running: RunningDelivery, window: ActiveWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    typing_started = threading.Event()
    typing_may_end = threading.Event()

    def type_slowly(text: str) -> None:
        typing_started.set()
        typing_may_end.wait(timeout=SECONDS_TO_WAIT_FOR_X)

    monkeypatch.setattr(running.keys, "type_text", type_slowly)
    running.delivery.deliver(1, window.window_id, "Hello")
    assert typing_started.wait(timeout=SECONDS_TO_WAIT_FOR_X)

    running.delivery.read_focused_window(2)

    assert running.inbox.get_nowait() == FocusedWindow(2, window.window_id)
    typing_may_end.set()
    assert running.next_answer() == Delivered(1)


def test_copies_and_text_run_in_job_order(running: RunningDelivery, window: ActiveWindow) -> None:
    running.delivery.copy("Salut")
    running.delivery.deliver(1, window.window_id, "Bună")

    assert running.next_answer() == Delivered(1)
    assert read_selection("CLIPBOARD") == "Bună"


def test_backspace_is_pressed_as_many_times_as_asked(running: RunningDelivery, window: ActiveWindow) -> None:
    running.delivery.erase(1, window.window_id, 3)

    assert running.next_answer() == Delivered(1)
    assert window.pressed_keysyms() == [XK.XK_BackSpace] * 3


def test_enter_is_pressed_once(running: RunningDelivery, window: ActiveWindow) -> None:
    running.delivery.press_enter(1, window.window_id)

    assert running.next_answer() == Delivered(1)
    assert window.pressed_keysyms() == [XK.XK_Return]


def test_no_backspace_or_enter_when_the_focus_moved(running: RunningDelivery, window: ActiveWindow) -> None:
    other_window = ActiveWindow()
    try:
        running.delivery.erase(1, window.window_id, 3)
        running.delivery.press_enter(2, window.window_id)

        assert running.next_answer() == WindowChanged(1)
        assert running.next_answer() == WindowChanged(2)
        assert other_window.pressed_keysyms() == []
    finally:
        other_window.close()


def test_a_failed_key_press_is_reported(
    running: RunningDelivery, window: ActiveWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_key_press(key_name: str, count: int) -> None:
        raise subprocess.CalledProcessError(1, ["xdotool", "key", key_name])

    monkeypatch.setattr(running.keys, "press_key", fail_key_press)
    running.delivery.press_enter(1, window.window_id)

    assert running.next_answer() == DeliveryFailed(1, "xdotool exited with code 1")
