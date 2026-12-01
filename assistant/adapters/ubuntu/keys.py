"""The Ubuntu keys module: grabs Space and Pause through X11, and injects every key the program types (AD-4)."""

import contextlib
import queue
import struct
import subprocess
import threading
from collections.abc import Iterator

# Two threads share the one display connection: the keys thread reads events, the delivery worker types.
import Xlib.threaded  # noqa: F401
from Xlib import XK, X, display
from Xlib.ext import ge, xinput, xtest
from Xlib.protocol import rq

from assistant.core.messages import InboxMessage, Key, KeyDown, KeyUp

# XI2 raw key event after the generic event header: deviceid, time, detail (the keycode), sourceid.
RAW_KEY_EVENT_LAYOUT = "=HIIH"


class UbuntuKeys:
    def __init__(self, inbox: queue.Queue[InboxMessage]) -> None:
        self._inbox = inbox
        self._display = display.Display()
        self._root = self._display.screen().root
        self._space_keycode = self._read_keycode(XK.XK_space, "space")
        self._keys_by_keycode: dict[int, Key] = {
            self._space_keycode: "space",
            self._read_keycode(XK.XK_Pause, "pause"): "pause",
        }
        self._lock_variants = self._read_lock_variants()
        self._xinput_opcode = self._display.display.get_extension_major(xinput.extname)
        # Read and written only on the keys thread.
        self._held_keys: set[Key] = set()
        # One injection at a time, each with the Space grab removed around it.
        self._injecting = threading.Lock()

    def run_forever(self) -> None:
        for keycode in self._keys_by_keycode:
            self._grab(keycode)
        # From XInput 2.1 on, raw events arrive even while a grab is active, such as the one an auto-repeat
        # press starts. python-xlib's own `query_version` announces 2.0, which would lose those releases.
        xinput.XIQueryVersion(
            display=self._display.display, opcode=self._xinput_opcode, major_version=2, minor_version=2
        )
        xinput.select_events(self._root, [(xinput.AllMasterDevices, [xinput.RawKeyReleaseMask])])
        self._display.flush()
        while True:
            self._handle(self._display.next_event())

    def type_space(self) -> None:
        """Types one space into the focused window and returns once the X server has it."""
        with self._injecting_with_space_ungrabbed():
            xtest.fake_input(self._display, X.KeyPress, self._space_keycode)
            xtest.fake_input(self._display, X.KeyRelease, self._space_keycode)

    def type_text(self, text: str) -> None:
        """Types text into the focused window and returns once it is in. Raises `CalledProcessError` on failure."""
        with self._injecting_with_space_ungrabbed():
            subprocess.run(["xdotool", "type", "--", text], check=True)

    def press_paste(self) -> None:
        """Presses Shift+Insert, which pastes in terminals and other programs alike, unlike Ctrl+V."""
        with self._injecting_with_space_ungrabbed():
            subprocess.run(["xdotool", "key", "shift+Insert"], check=True)

    @contextlib.contextmanager
    def _injecting_with_space_ungrabbed(self) -> Iterator[None]:
        with self._injecting:
            self._ungrab(self._space_keycode)
            # xdotool injects on its own connection, so the ungrab must reach the X server before it starts.
            self._display.sync()
            try:
                yield
            finally:
                self._grab(self._space_keycode)
                self._display.sync()

    def _handle(self, event: rq.Event) -> None:
        if event.type == X.KeyPress:
            self._handle_grabbed_press(event.detail)
            return
        if event.type == X.KeyRelease:
            self._handle_release_while_grabbed(event)
            return
        is_xinput_event = event.type == ge.GenericEventCode and event.extension == self._xinput_opcode
        if is_xinput_event and event.evtype == xinput.RawKeyRelease:
            _device_id, _time, keycode, _source_id = struct.unpack_from(RAW_KEY_EVENT_LAYOUT, event.data)
            self._report_release(keycode)

    def _handle_grabbed_press(self, keycode: int) -> None:
        # The grab started by the press ends at once, so keys typed while Space is down reach the window.
        self._ungrab_keyboard()
        key = self._keys_by_keycode.get(keycode)
        # Another key pressed in the instant before the ungrab comes here too; auto-repeat shows only as more
        # grabbed presses, as the raw events have no repeats.
        if key is None or key in self._held_keys:
            return
        self._held_keys.add(key)
        self._inbox.put(KeyDown(key))

    def _handle_release_while_grabbed(self, release: rq.Event) -> None:
        # A plain release reaches this connection only while the grab is still active: the X server sometimes
        # ignores the ungrab after a grabbed press (cause unknown), so it is sent again. The raw release of the
        # same key press does not arrive then.
        self._ungrab_keyboard()
        next_event = self._next_event_if_pending()
        # Auto-repeat sends a release and a press with the same timestamp together (AD-4).
        is_auto_repeat = (
            next_event is not None
            and next_event.type == X.KeyPress
            and next_event.detail == release.detail
            and next_event.time == release.time
        )
        if not is_auto_repeat:
            self._report_release(release.detail)
        if next_event is not None:
            self._handle(next_event)

    def _report_release(self, keycode: int) -> None:
        key = self._keys_by_keycode.get(keycode)
        # Only a reported press has a release to report, so the release of the program's own space is ignored,
        # and a release is never reported twice.
        if key is None or key not in self._held_keys:
            return
        self._held_keys.remove(key)
        self._inbox.put(KeyUp(key))

    def _next_event_if_pending(self) -> rq.Event | None:
        if self._display.pending_events() == 0:
            return None
        return self._display.next_event()

    def _ungrab_keyboard(self) -> None:
        self._display.ungrab_keyboard(X.CurrentTime)
        self._display.flush()

    def _read_keycode(self, keysym: int, key: Key) -> int:
        keycode = self._display.keysym_to_keycode(keysym)
        # Keycode 0 means no key types it, and grabbing 0 (X.AnyKey) would grab every key.
        if keycode == 0:
            raise RuntimeError(f"no key on this keyboard is mapped to {key}")
        return keycode

    def _read_lock_variants(self) -> list[int]:
        num_lock_keycode = self._display.keysym_to_keycode(XK.XK_Num_Lock)
        modifier_mapping = self._display.get_modifier_mapping()
        num_lock_mask = next(
            1 << modifier_index
            for modifier_index, keycodes in enumerate(modifier_mapping)
            if num_lock_keycode in keycodes
        )
        return [0, X.LockMask, num_lock_mask, X.LockMask | num_lock_mask]

    def _grab(self, keycode: int) -> None:
        for modifiers in self._lock_variants:
            self._root.grab_key(keycode, modifiers, False, X.GrabModeAsync, X.GrabModeAsync)

    def _ungrab(self, keycode: int) -> None:
        for modifiers in self._lock_variants:
            self._root.ungrab_key(keycode, modifiers)
