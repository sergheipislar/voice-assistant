"""The Ubuntu keys module: grabs the recording key through X11, and injects every key the program presses (AD-4)."""

import contextlib
import queue
import struct
import subprocess
import threading
from collections.abc import Iterator

# Two threads share the one display connection: the keys thread reads events, the delivery worker types.
import Xlib.threaded  # noqa: F401
from Xlib import XK, X, display
from Xlib.error import BadAccess, CatchError, ConnectionClosedError
from Xlib.ext import ge, xinput
from Xlib.protocol import rq

from assistant.adapters.shared.settings_file import CannotRunError, InvalidSettingsError
from assistant.adapters.shared.supervisor import Supervisor
from assistant.core.messages import InboxMessage, KeyDown

# XI2 raw key event after the generic event header: deviceid, time, detail (the keycode), sourceid.
RAW_KEY_EVENT_LAYOUT = "=HIIH"
# Ubuntu's default modifier map puts Alt on Mod1 and Super on Mod4.
MODIFIER_MASKS = {"ctrl": X.ControlMask, "shift": X.ShiftMask, "alt": X.Mod1Mask, "super": X.Mod4Mask}
# Every X key name by its lowercase spelling, so the case of `record_key` doesn't matter.
KEYSYMS_BY_LOWERCASE_NAME: dict[str, int] = {
    name.removeprefix("XK_").lower(): keysym for name, keysym in vars(XK).items() if name.startswith("XK_")
}


class UbuntuKeys:
    def __init__(self, inbox: queue.Queue[InboxMessage], record_key: str, supervisor: Supervisor) -> None:
        """`record_key` is the setting (AD-4). Raises `InvalidSettingsError` when no key on this keyboard is named
        that way."""
        self._inbox = inbox
        self._record_key = record_key
        self._supervisor = supervisor
        self._display = display.Display()
        self._root = self._display.screen().root
        *modifier_names, key_name = record_key.lower().split("+")
        self._record_keycode = self._read_keycode(key_name)
        self._grabbed_modifiers = self._read_grabbed_modifiers(modifier_names)
        self._xinput_opcode = self._display.display.get_extension_major(xinput.extname)
        # Read and written only on the keys thread.
        self._is_record_key_down = False
        # One injection at a time, each with the recording key grab removed around it.
        self._injecting = threading.Lock()
        # Set once by `release`, from any thread; from then on the key is never grabbed again (AD-4).
        self._is_released = False

    def run_forever(self) -> None:
        try:
            self._grab_and_read_keys()
        except ConnectionClosedError:
            # The session is ending: a normal stop (AD-12).
            self._supervisor.request_stop(0, "display connection lost")

    def release(self) -> None:
        self._is_released = True
        # Once the connection is gone, the X server has already dropped the grab itself.
        with contextlib.suppress(ConnectionClosedError):
            self._ungrab_record_key()
            self._display.sync()

    def _grab_and_read_keys(self) -> None:
        self._grab_record_key()
        # From XInput 2.1 on, raw events arrive even while a grab is active, such as the one an auto-repeat
        # press starts. python-xlib's own `query_version` announces 2.0, which would lose those releases.
        xinput.XIQueryVersion(
            display=self._display.display, opcode=self._xinput_opcode, major_version=2, minor_version=2
        )
        xinput.select_events(self._root, [(xinput.AllMasterDevices, [xinput.RawKeyReleaseMask])])
        self._display.flush()
        while True:
            self._handle(self._display.next_event())

    def type_text(self, text: str) -> None:
        """Types text into the focused window and returns once it is in. Raises `CalledProcessError` on failure."""
        with self._injecting_with_record_key_ungrabbed():
            subprocess.run(["xdotool", "type", "--", text], check=True)

    def press_paste(self) -> None:
        """Presses Shift+Insert, which pastes in terminals and other programs alike, unlike Ctrl+V."""
        with self._injecting_with_record_key_ungrabbed():
            subprocess.run(["xdotool", "key", "shift+Insert"], check=True)

    def press_key(self, key_name: str, count: int) -> None:
        """Presses the X key `count` times and returns once they are in. Raises `CalledProcessError` on failure."""
        with self._injecting_with_record_key_ungrabbed():
            subprocess.run(["xdotool", "key", "--repeat", str(count), key_name], check=True)

    @contextlib.contextmanager
    def _injecting_with_record_key_ungrabbed(self) -> Iterator[None]:
        with self._injecting:
            self._ungrab_record_key()
            # xdotool injects on its own connection, so the ungrab must reach the X server before it starts.
            self._display.sync()
            try:
                yield
            finally:
                if not self._is_released:
                    self._grab_record_key()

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
            self._note_release(keycode)

    def _handle_grabbed_press(self, keycode: int) -> None:
        # The grab started by the press ends at once, so other keys typed while it is down reach the window.
        self._ungrab_keyboard()
        # Another key pressed in the instant before the ungrab comes here too; auto-repeat shows only as more
        # grabbed presses, as the raw events have no repeats.
        if keycode != self._record_keycode or self._is_record_key_down:
            return
        self._is_record_key_down = True
        self._inbox.put(KeyDown())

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
            self._note_release(release.detail)
        if next_event is not None:
            self._handle(next_event)

    def _note_release(self, keycode: int) -> None:
        if keycode == self._record_keycode:
            self._is_record_key_down = False

    def _next_event_if_pending(self) -> rq.Event | None:
        if self._display.pending_events() == 0:
            return None
        return self._display.next_event()

    def _ungrab_keyboard(self) -> None:
        self._display.ungrab_keyboard(X.CurrentTime)
        self._display.flush()

    def _read_keycode(self, key_name: str) -> int:
        keysym = KEYSYMS_BY_LOWERCASE_NAME.get(key_name)
        if keysym is None:
            raise InvalidSettingsError(f"record_key: X has no key named {key_name!r}")
        keycode = self._display.keysym_to_keycode(keysym)
        # Keycode 0 means no key types it, and grabbing 0 (X.AnyKey) would grab every key.
        if keycode == 0:
            raise InvalidSettingsError(f"record_key: no key on this keyboard types {key_name!r}")
        return keycode

    def _read_grabbed_modifiers(self, modifier_names: list[str]) -> list[int]:
        """The named modifiers, alone and with each lock variant, as Num Lock and Caps Lock don't count (AD-4)."""
        named_modifiers = 0
        for modifier_name in modifier_names:
            named_modifiers |= MODIFIER_MASKS[modifier_name]
        return [named_modifiers | lock_variant for lock_variant in self._read_lock_variants()]

    def _read_lock_variants(self) -> list[int]:
        num_lock_keycode = self._display.keysym_to_keycode(XK.XK_Num_Lock)
        modifier_mapping = self._display.get_modifier_mapping()
        num_lock_mask = next(
            1 << modifier_index
            for modifier_index, keycodes in enumerate(modifier_mapping)
            if num_lock_keycode in keycodes
        )
        return [0, X.LockMask, num_lock_mask, X.LockMask | num_lock_mask]

    def _grab_record_key(self) -> None:
        """Raises `CannotRunError` when another program already holds the recording key."""
        refusal = CatchError(BadAccess)
        for modifiers in self._grabbed_modifiers:
            self._root.grab_key(
                self._record_keycode, modifiers, False, X.GrabModeAsync, X.GrabModeAsync, onerror=refusal
            )
        # The refusal arrives as an error only once the X server has answered.
        self._display.sync()
        if refusal.get_error() is not None:
            raise CannotRunError(f"record_key {self._record_key} is taken by another program")

    def _ungrab_record_key(self) -> None:
        for modifiers in self._grabbed_modifiers:
            self._root.ungrab_key(self._record_keycode, modifiers)
