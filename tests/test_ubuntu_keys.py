"""The Ubuntu keys module against a private, invisible X server (Xvfb), driven by xdotool (AD-11)."""

import queue
import select
import subprocess
import threading
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from x_server import SECONDS_TO_WAIT_FOR_X, needs_x_server, run_until_the_x_server_ends, start_xvfb, xdotool
from Xlib import XK, X, display
from Xlib.protocol import event, rq

from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.core.messages import InboxMessage, KeyDown, KeyUp

pytestmark = needs_x_server

INBOX_MARKER: list[InboxMessage] = [KeyDown("pause"), KeyUp("pause"), KeyDown("space"), KeyUp("space")]
# Keysym names of the keys the tests look for in the window; any other key is "other".
NAMED_KEYS = ["space", "Pause", "a", "b", "z"]


@dataclass(frozen=True)
class WindowKeyEvent:
    kind: str
    key: str


class RecordingWindow:
    """A focused window on its own connection that records the key events it receives."""

    def __init__(self) -> None:
        self._display = display.Display()
        root = self._display.screen().root
        self._window = root.create_window(
            0, 0, 100, 100, 0, X.CopyFromParent, event_mask=X.KeyPressMask | X.KeyReleaseMask
        )
        self._window.map()
        self._window.set_input_focus(X.RevertToParent, X.CurrentTime)
        self._display.sync()
        self._names_by_keycode = {self._keycode(name): name for name in NAMED_KEYS}

    def close(self) -> None:
        self._display.close()

    def take_key_events_until_marker(self) -> list[WindowKeyEvent]:
        """Presses the marker key `z`; the events before its press are the ones that came before it."""
        xdotool("key", "z")
        key_events: list[WindowKeyEvent] = []
        while (key_event := self._next_key_event()) != WindowKeyEvent("press", "z"):
            key_events.append(key_event)
        return key_events

    def _next_key_event(self) -> WindowKeyEvent:
        event = self._next_event()
        # X sends every client a MappingNotify when xdotool changes the keyboard mapping, whatever it selected.
        while event.type == X.MappingNotify:
            event = self._next_event()
        kind = "press" if event.type == X.KeyPress else "release"
        return WindowKeyEvent(kind, self._names_by_keycode.get(event.detail, "other"))

    def _next_event(self) -> rq.Event:
        while self._display.pending_events() == 0:
            readable, _, _ = select.select([self._display], [], [], SECONDS_TO_WAIT_FOR_X)
            if not readable:
                raise TimeoutError("the window received no key event")
        return self._display.next_event()

    def _keycode(self, keysym_name: str) -> int:
        return self._display.keysym_to_keycode(XK.string_to_keysym(keysym_name))


def take_messages_until_marker(inbox: queue.Queue[InboxMessage]) -> list[InboxMessage]:
    """Taps Pause, then Space, which no test ends with; the messages before them are the ones that came before."""
    xdotool("key", "Pause", "key", "space")
    messages: list[InboxMessage] = []
    while messages[-len(INBOX_MARKER) :] != INBOX_MARKER:
        messages.append(inbox.get(timeout=SECONDS_TO_WAIT_FOR_X))
    return messages[: -len(INBOX_MARKER)]


def wait_until_grabbed(inbox: queue.Queue[InboxMessage]) -> None:
    """Presses Pause until the keys thread reports it, which shows its grab is in place."""
    for _ in range(50):
        xdotool("key", "Pause")
        try:
            message = inbox.get(timeout=0.1)
        except queue.Empty:
            continue
        assert message == KeyDown("pause")
        # A slow answer to an earlier try leaves more Pause presses behind: take them all.
        take_messages_until_marker(inbox)
        return
    raise TimeoutError("the keys thread never grabbed Pause")


@dataclass(frozen=True)
class RunningKeys:
    keys: UbuntuKeys
    inbox: queue.Queue[InboxMessage]


@pytest.fixture(scope="module")
def running_keys() -> Iterator[RunningKeys]:
    xvfb, display_name = start_xvfb()
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("DISPLAY", display_name)
            inbox: queue.Queue[InboxMessage] = queue.Queue()
            keys = UbuntuKeys(inbox)
            keys_thread = threading.Thread(
                target=run_until_the_x_server_ends, args=[keys.run_forever], name="keys", daemon=True
            )
            keys_thread.start()
            wait_until_grabbed(inbox)
            yield RunningKeys(keys, inbox)
    finally:
        xvfb.terminate()
        xvfb.wait()
    keys_thread.join(timeout=SECONDS_TO_WAIT_FOR_X)


@pytest.fixture
def inbox(running_keys: RunningKeys) -> queue.Queue[InboxMessage]:
    return running_keys.inbox


@pytest.fixture
def window(running_keys: RunningKeys) -> Iterator[RecordingWindow]:
    recording_window = RecordingWindow()
    yield recording_window
    recording_window.close()


def presses(key_events: list[WindowKeyEvent]) -> list[str]:
    return [key_event.key for key_event in key_events if key_event.kind == "press"]


def test_a_space_tap_is_reported_and_kept_from_the_window(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("key", "space")

    assert take_messages_until_marker(inbox) == [KeyDown("space"), KeyUp("space")]
    assert "space" not in presses(window.take_key_events_until_marker())


def test_a_held_space_is_one_press_and_one_release_despite_auto_repeat(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("keydown", "space", "sleep", "1.5", "keyup", "space")

    assert take_messages_until_marker(inbox) == [KeyDown("space"), KeyUp("space")]
    assert "space" not in presses(window.take_key_events_until_marker())


def test_pause_is_reported_and_kept_from_the_window(inbox: queue.Queue[InboxMessage], window: RecordingWindow) -> None:
    xdotool("key", "Pause")

    assert take_messages_until_marker(inbox) == [KeyDown("pause"), KeyUp("pause")]
    assert presses(window.take_key_events_until_marker()) == []


@pytest.mark.parametrize("key", ["space", "Pause"])
@pytest.mark.parametrize("modifier", ["ctrl", "alt", "super", "shift"])
def test_a_key_with_a_modifier_passes_through_unreported(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow, modifier: str, key: str
) -> None:
    xdotool("key", f"{modifier}+{key}")

    assert take_messages_until_marker(inbox) == []
    assert key in presses(window.take_key_events_until_marker())


@pytest.mark.parametrize("lock_key", ["Caps_Lock", "Num_Lock"])
def test_a_space_tap_with_a_lock_key_on_is_still_reported_and_kept_from_the_window(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow, lock_key: str
) -> None:
    xdotool("key", lock_key, "key", "space", "key", lock_key)

    assert take_messages_until_marker(inbox) == [KeyDown("space"), KeyUp("space")]
    assert "space" not in presses(window.take_key_events_until_marker())


def test_the_programs_own_space_reaches_the_window_unreported(
    running_keys: RunningKeys, inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    running_keys.keys.type_space()

    assert window.take_key_events_until_marker() == [
        WindowKeyEvent("press", "space"),
        WindowKeyEvent("release", "space"),
    ]
    assert take_messages_until_marker(inbox) == []


def test_the_programs_own_typed_text_reaches_the_window_unreported(
    running_keys: RunningKeys, inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    running_keys.keys.type_text("a b")

    assert presses(window.take_key_events_until_marker()) == ["a", "space", "b"]
    assert take_messages_until_marker(inbox) == []


def test_space_is_grabbed_again_after_xdotool_fails(
    running_keys: RunningKeys, inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    def fail_xdotool(*arguments: object, **options: object) -> None:
        raise subprocess.CalledProcessError(1, ["xdotool"])

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(subprocess, "run", fail_xdotool)
        with pytest.raises(subprocess.CalledProcessError):
            running_keys.keys.type_text("a")

    xdotool("key", "space")

    assert take_messages_until_marker(inbox) == [KeyDown("space"), KeyUp("space")]
    assert "space" not in presses(window.take_key_events_until_marker())


def test_a_key_pressed_while_space_is_down_reaches_the_window_in_order(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("key", "a", "keydown", "space", "keydown", "b", "keyup", "space", "keyup", "b")

    assert take_messages_until_marker(inbox) == [KeyDown("space"), KeyUp("space")]
    assert presses(window.take_key_events_until_marker()) == ["a", "b"]


def test_a_release_reaching_the_keys_thread_while_its_grab_is_stuck_is_reported(running_keys: RunningKeys) -> None:
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    keys = UbuntuKeys(inbox)
    space_keycode = display.Display().keysym_to_keycode(XK.XK_space)

    keys._handle(built_key_event(event.KeyPress, space_keycode, time=1000))
    keys._handle(built_key_event(event.KeyRelease, space_keycode, time=2000))

    assert [inbox.get_nowait(), inbox.get_nowait()] == [KeyDown("space"), KeyUp("space")]
    assert inbox.empty()


def built_key_event(event_class: type[rq.Event], keycode: int, time: int) -> rq.Event:
    """A core key event as the X server would send it to the keys connection."""
    return event_class(
        detail=keycode,
        time=time,
        root=X.NONE,
        window=X.NONE,
        child=X.NONE,
        root_x=0,
        root_y=0,
        event_x=0,
        event_y=0,
        state=0,
        same_screen=1,
        sequence_number=0,
    )
