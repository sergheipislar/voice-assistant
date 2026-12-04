"""The Ubuntu keys module against a private, invisible X server (Xvfb), driven by xdotool (AD-11)."""

import contextlib
import queue
import select
import subprocess
import threading
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from x_server import SECONDS_TO_WAIT_FOR_X, needs_x_server, start_xvfb, xdotool
from Xlib import XK, X, display
from Xlib.protocol import event, rq

from assistant.adapters.shared.settings_file import CannotRunError, InvalidSettingsError
from assistant.adapters.shared.supervisor import StopRequest, Supervisor
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.core.messages import InboxMessage, KeyDown

pytestmark = needs_x_server

RECORD_KEY = "ctrl+space"
# Keysym names of the keys the tests look for in the window; any other key, such as Ctrl, is "other".
NAMED_KEYS = ["space", "a", "b", "r", "z"]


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


def presses(key_events: list[WindowKeyEvent]) -> list[str]:
    """The named keys pressed in the window, in order."""
    return [key_event.key for key_event in key_events if key_event.kind == "press" and key_event.key != "other"]


def take_reports(inbox: queue.Queue[InboxMessage], report_count: int) -> None:
    """Takes the expected `KeyDown`s, then presses the recording key as a marker and takes its `KeyDown`. An extra
    report came before the marker's, so the marker's is left on the inbox, for the test's last check."""
    for _ in range(report_count):
        assert inbox.get(timeout=SECONDS_TO_WAIT_FOR_X) == KeyDown()
    xdotool("key", RECORD_KEY)
    assert inbox.get(timeout=SECONDS_TO_WAIT_FOR_X) == KeyDown()


def wait_until_grabbed(inbox: queue.Queue[InboxMessage], record_key: str) -> None:
    """Presses the recording key until the window no longer gets it: the X server then sent it to the grab."""
    # In lowercase, as xdotool would add Shift for an uppercase letter.
    combination = record_key.lower()
    key_name = combination.split("+")[-1]
    window = RecordingWindow()
    try:
        for _ in range(50):
            xdotool("key", combination)
            if key_name not in presses(window.take_key_events_until_marker()):
                assert inbox.get(timeout=SECONDS_TO_WAIT_FOR_X) == KeyDown()
                return
    finally:
        window.close()
    raise TimeoutError(f"the keys thread never grabbed {record_key}")


@dataclass(frozen=True)
class RunningKeys:
    keys: UbuntuKeys
    inbox: queue.Queue[InboxMessage]
    supervisor: Supervisor
    keys_thread: threading.Thread


@contextlib.contextmanager
def keys_running_on_xvfb(record_key: str) -> Iterator[RunningKeys]:
    xvfb, display_name = start_xvfb()
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("DISPLAY", display_name)
            inbox: queue.Queue[InboxMessage] = queue.Queue()
            supervisor = Supervisor()
            keys = UbuntuKeys(inbox, record_key, supervisor)
            keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
            keys_thread.start()
            wait_until_grabbed(inbox, record_key)
            yield RunningKeys(keys, inbox, supervisor, keys_thread)
    finally:
        xvfb.terminate()
        xvfb.wait()
    keys_thread.join(timeout=SECONDS_TO_WAIT_FOR_X)


@pytest.fixture(scope="module")
def running_keys() -> Iterator[RunningKeys]:
    with keys_running_on_xvfb(RECORD_KEY) as running:
        yield running


@pytest.fixture
def inbox(running_keys: RunningKeys) -> queue.Queue[InboxMessage]:
    return running_keys.inbox


@pytest.fixture
def window(running_keys: RunningKeys) -> Iterator[RecordingWindow]:
    recording_window = RecordingWindow()
    yield recording_window
    recording_window.close()


def test_the_record_key_is_reported_and_kept_from_the_window(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("key", "ctrl+space")

    take_reports(inbox, 1)
    assert presses(window.take_key_events_until_marker()) == []
    assert inbox.empty()


def test_a_held_record_key_is_reported_once_despite_auto_repeat(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("keydown", "ctrl", "keydown", "space", "sleep", "1.5", "keyup", "space", "keyup", "ctrl")

    take_reports(inbox, 1)
    assert presses(window.take_key_events_until_marker()) == []
    assert inbox.empty()


@pytest.mark.parametrize(
    "combination",
    [
        pytest.param("space", id="no modifier"),
        pytest.param("ctrl+shift+space", id="ctrl and shift"),
        pytest.param("alt+space", id="alt"),
        pytest.param("super+space", id="super"),
    ],
)
def test_the_key_with_other_modifiers_passes_through_unreported(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow, combination: str
) -> None:
    xdotool("key", combination)

    assert presses(window.take_key_events_until_marker()) == ["space"]
    assert inbox.empty()


@pytest.mark.parametrize("lock_key", ["Caps_Lock", "Num_Lock"])
def test_the_record_key_with_a_lock_key_on_is_still_reported_and_kept_from_the_window(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow, lock_key: str
) -> None:
    xdotool("key", lock_key, "key", "ctrl+space", "key", lock_key)

    take_reports(inbox, 1)
    assert presses(window.take_key_events_until_marker()) == []
    assert inbox.empty()


def test_a_key_pressed_while_the_record_key_is_down_reaches_the_window_in_order(
    inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("key", "a", "keydown", "ctrl", "keydown", "space", "keydown", "b")
    xdotool("keyup", "space", "keyup", "b", "keyup", "ctrl")

    take_reports(inbox, 1)
    assert presses(window.take_key_events_until_marker()) == ["a", "b"]
    assert inbox.empty()


def test_the_programs_own_typed_text_reaches_the_window_unreported_while_ctrl_is_held(
    running_keys: RunningKeys, inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    xdotool("keydown", "ctrl")
    running_keys.keys.type_text("a b")
    xdotool("keyup", "ctrl")

    assert presses(window.take_key_events_until_marker()) == ["a", "space", "b"]
    assert inbox.empty()


def test_the_record_key_is_grabbed_again_after_xdotool_fails(
    running_keys: RunningKeys, inbox: queue.Queue[InboxMessage], window: RecordingWindow
) -> None:
    def fail_xdotool(*arguments: object, **options: object) -> None:
        raise subprocess.CalledProcessError(1, ["xdotool"])

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(subprocess, "run", fail_xdotool)
        with pytest.raises(subprocess.CalledProcessError):
            running_keys.keys.type_text("a")

    xdotool("key", "ctrl+space")

    take_reports(inbox, 1)
    assert presses(window.take_key_events_until_marker()) == []
    assert inbox.empty()


@pytest.mark.parametrize("record_key", ["Ctrl+Alt+R", "Shift+R", "Super+R"])
def test_another_record_key_from_the_settings_is_grabbed_instead_in_any_case(record_key: str) -> None:
    with keys_running_on_xvfb(record_key) as running:
        window = RecordingWindow()
        xdotool("key", record_key.lower(), "key", "ctrl+space")
        key_events = window.take_key_events_until_marker()
        window.close()

        assert running.inbox.get(timeout=SECONDS_TO_WAIT_FOR_X) == KeyDown()
        assert presses(key_events) == ["space"]
        assert running.inbox.empty()


@pytest.mark.parametrize(
    "record_key",
    [pytest.param("ctrl+nosuchkey", id="unknown to X"), pytest.param("ctrl+F35", id="on no key of this keyboard")],
)
def test_a_record_key_no_key_types_is_rejected_naming_the_setting(running_keys: RunningKeys, record_key: str) -> None:
    with pytest.raises(InvalidSettingsError, match="record_key"):
        UbuntuKeys(queue.Queue(), record_key, Supervisor())


def test_a_record_key_another_program_holds_stops_the_start_naming_the_setting(running_keys: RunningKeys) -> None:
    second_keys = UbuntuKeys(queue.Queue(), RECORD_KEY, Supervisor())

    with pytest.raises(CannotRunError, match=r"^record_key ctrl\+space is taken by another program$"):
        second_keys.run_forever()


def test_released_keys_never_grab_the_record_key_again_even_after_typing() -> None:
    with keys_running_on_xvfb(RECORD_KEY) as running:
        window = RecordingWindow()
        running.keys.release()
        running.keys.type_text("a")
        xdotool("key", "ctrl+space")
        key_events = window.take_key_events_until_marker()
        window.close()

        assert presses(key_events) == ["a", "space"]
        assert running.inbox.empty()


def test_a_lost_display_connection_asks_for_a_normal_stop() -> None:
    with keys_running_on_xvfb(RECORD_KEY) as running:
        pass
    running.keys_thread.join(timeout=SECONDS_TO_WAIT_FOR_X)

    assert running.supervisor._stop_requests.get_nowait() == StopRequest(0, "display connection lost")


def test_auto_repeat_presses_are_reported_once(running_keys: RunningKeys) -> None:
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    keys = UbuntuKeys(inbox, RECORD_KEY, Supervisor())
    space_keycode = display.Display().keysym_to_keycode(XK.XK_space)

    for time in [1000, 1500, 1530]:
        keys._handle(built_key_event(event.KeyPress, space_keycode, time))

    assert inbox.get_nowait() == KeyDown()
    assert inbox.empty()


def test_a_release_reaching_the_keys_thread_while_its_grab_is_stuck_ends_the_press(
    running_keys: RunningKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    keys = UbuntuKeys(inbox, RECORD_KEY, Supervisor())
    space_keycode = display.Display().keysym_to_keycode(XK.XK_space)
    # The auto-repeat press that comes with the first release, then nothing after the real release.
    pending_events = iter([built_key_event(event.KeyPress, space_keycode, 2000), None])
    monkeypatch.setattr(keys, "_next_event_if_pending", lambda: next(pending_events))

    keys._handle(built_key_event(event.KeyPress, space_keycode, 1000))
    keys._handle(built_key_event(event.KeyRelease, space_keycode, 2000))
    keys._handle(built_key_event(event.KeyRelease, space_keycode, 3000))
    keys._handle(built_key_event(event.KeyPress, space_keycode, 4000))

    assert [inbox.get_nowait(), inbox.get_nowait()] == [KeyDown(), KeyDown()]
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
        state=X.ControlMask,
        same_screen=1,
        sequence_number=0,
    )
