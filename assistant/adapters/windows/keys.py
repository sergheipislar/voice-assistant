"""The Windows keys module: a keyboard hook takes the recording key, and Unicode key input types every key the
program presses (AD-4)."""

import ctypes
import logging
import queue
import sys
import threading
from ctypes import wintypes
from typing import Protocol

from pynput import keyboard

from assistant.adapters.windows.record_key import held_modifiers, parse_record_key
from assistant.core.messages import InboxMessage, KeyDown

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

logger = logging.getLogger(__name__)

KEY_UP_MESSAGES = {0x0101, 0x0105}  # WM_KEYUP, WM_SYSKEYUP
LLKHF_INJECTED = 0x10
KEY_IS_DOWN = 0x8000
KEY_WAS_PRESSED = 0x0001
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
VK_SHIFT = 0x10
VK_INSERT = 0x2D
ERROR_ACCESS_DENIED = 5
MAPVK_VK_TO_VSC = 0
HEALTH_CHECK_SECONDS = 0.2

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = wintypes.SHORT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT


class HookEvent(Protocol):
    """The fields of Windows' KBDLLHOOKSTRUCT that the filter reads, with Windows' names."""

    vkCode: int  # noqa: N815
    flags: int


class KeyboardInput(ctypes.Structure):
    # Windows' KEYBDINPUT.
    _fields_ = [
        ("virtual_key", wintypes.WORD),
        ("scan_code", wintypes.WORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra_info", ctypes.c_size_t),
    ]


class InputUnion(ctypes.Union):
    # SendInput refuses an INPUT of the wrong size, and the union's largest member, MOUSEINPUT, is 32 bytes.
    _fields_ = [("keyboard", KeyboardInput), ("size_of_mouse_input", ctypes.c_byte * 32)]


class InputEvent(ctypes.Structure):
    # Windows' INPUT.
    _fields_ = [("type", wintypes.DWORD), ("union", InputUnion)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(InputEvent), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT


def press_paste() -> None:
    """Presses Shift+Insert, which pastes in Notepad, Windows Terminal and the old console window. Raises `OSError`
    when Windows refuses."""
    shift_scan_code = user32.MapVirtualKeyW(VK_SHIFT, MAPVK_VK_TO_VSC)
    insert_scan_code = user32.MapVirtualKeyW(VK_INSERT, MAPVK_VK_TO_VSC)
    # Without the extended flag, Insert is the number pad's 0 key.
    events = [
        key_event(VK_SHIFT, shift_scan_code, 0),
        key_event(VK_INSERT, insert_scan_code, KEYEVENTF_EXTENDEDKEY),
        key_event(VK_INSERT, insert_scan_code, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP),
        key_event(VK_SHIFT, shift_scan_code, KEYEVENTF_KEYUP),
    ]
    send_all(events)


def press_key(virtual_key: int, count: int) -> None:
    """Presses the key `count` times, and returns once Windows has taken them. Raises `OSError` when Windows
    refuses."""
    # Some console programs read the scan code rather than the virtual key.
    scan_code = user32.MapVirtualKeyW(virtual_key, MAPVK_VK_TO_VSC)
    one_press = [key_event(virtual_key, scan_code, 0), key_event(virtual_key, scan_code, KEYEVENTF_KEYUP)]
    send_all(one_press * count)


def key_event(virtual_key: int, scan_code: int, flags: int, extra_info: int = 0) -> InputEvent:
    key = KeyboardInput(virtual_key=virtual_key, scan_code=scan_code, flags=flags, extra_info=extra_info)
    return InputEvent(type=INPUT_KEYBOARD, union=InputUnion(keyboard=key))


def send_input(events: list[InputEvent]) -> int:
    """How many events Windows took."""
    event_array = (InputEvent * len(events))(*events)
    sent_count: int = user32.SendInput(len(events), event_array, ctypes.sizeof(InputEvent))
    return sent_count


def send_all(events: list[InputEvent]) -> None:
    sent_count = send_input(events)
    if sent_count < len(events):
        # SendInput may take fewer events without setting an error code; "Access is denied" stands in for it then.
        # Input into a window run as administrator is dropped without a word: every event counts as taken.
        raise ctypes.WinError(ctypes.get_last_error() or ERROR_ACCESS_DENIED)


def read_key_state(virtual_key: int) -> int:
    """Windows' state of the key: `KEY_IS_DOWN`, and `KEY_WAS_PRESSED` since the last read."""
    key_state: int = user32.GetAsyncKeyState(virtual_key)
    return key_state


def is_key_down(virtual_key: int) -> bool:
    return bool(read_key_state(virtual_key) & KEY_IS_DOWN)


class WindowsKeys:
    def __init__(self, inbox: queue.Queue[InboxMessage], record_key: str) -> None:
        """`record_key` is the setting (AD-4). Raises `InvalidSettingsError` when Windows has no key named that
        way."""
        self._inbox = inbox
        self._record_key = parse_record_key(record_key)
        # Read and written only on the hook thread, and set by `_install_hook` before a new one starts.
        self._is_record_key_down = False
        # Read and written only on the keys thread, by the health check.
        self._was_record_key_down = False
        # Set once by `release`, from any thread; from then on the hook is never installed again (AD-4).
        self._released = threading.Event()
        # Guards `_listener`: the keys thread installs the hook again, and `release` comes from any thread.
        self._listener_lock = threading.Lock()
        self._listener = self._new_listener()

    def run_forever(self) -> None:
        self._install_hook(is_record_key_down=False)
        while not self._released.wait(HEALTH_CHECK_SECONDS):
            self._check_for_missed_press()

    def release(self) -> None:
        with self._listener_lock:
            self._released.set()
            self._listener.stop()

    def _install_hook(self, is_record_key_down: bool) -> None:
        """A new listener each time, as a stopped pynput listener can't start again."""
        listener = self._new_listener()
        with self._listener_lock:
            if self._released.is_set():
                return
            self._listener.stop()
            # stop() only asks the old hook thread to end: it must have ended before the flag is reset. A listener
            # never started (the first one) has no thread to wait for.
            if self._listener.is_alive():
                self._listener.join()
            self._is_record_key_down = is_record_key_down
            self._listener = listener
            listener.start()
        listener.wait()

    def _new_listener(self) -> keyboard.Listener:
        listener = keyboard.Listener(win32_event_filter=self._filter)
        # pynput makes the hook thread itself, as a daemon thread; only its name is set here.
        listener.name = "keys-hook"
        return listener

    def _check_for_missed_press(self) -> None:
        """A press the hook takes never reaches Windows' key state. So a new press of the recording key with
        exactly its modifiers in that state means Windows removed the hook, which it does silently to a hook that
        once answers too slowly (AD-4)."""
        key_state = read_key_state(self._record_key.virtual_key)
        is_down = bool(key_state & KEY_IS_DOWN)
        is_new_press = not self._was_record_key_down and (is_down or bool(key_state & KEY_WAS_PRESSED))
        self._was_record_key_down = is_down
        if not is_new_press or held_modifiers(is_key_down) != self._record_key.modifiers:
            return
        logger.warning("the keyboard hook missed the recording key: installing it again")
        # Still held: the new hook then takes the key's repeats and release as part of this press.
        self._install_hook(is_record_key_down=is_down)
        self._inbox.put(KeyDown())

    def _filter(self, message: int, hook_event: HookEvent) -> bool:
        """pynput calls this inside the hook for every key event. Returning False keeps the event from pynput's own
        callbacks, which this program doesn't use, not from the windows."""
        if self._is_taken(message, hook_event):
            # pynput's way to keep the event from every window: an exception, which ends this call.
            self._listener.suppress_event()
        return False

    def _is_taken(self, message: int, hook_event: HookEvent) -> bool:
        """Posts `KeyDown` for a press of the recording key; returns whether the event goes to no window. Must
        return fast: Windows removes a hook that answers too slowly (AD-4)."""
        if hook_event.flags & LLKHF_INJECTED or hook_event.vkCode != self._record_key.virtual_key:
            return False
        if message in KEY_UP_MESSAGES:
            was_record_key_down = self._is_record_key_down
            self._is_record_key_down = False
            return was_record_key_down
        # Auto-repeat of a press already taken.
        if self._is_record_key_down:
            return True
        if held_modifiers(is_key_down) != self._record_key.modifiers:
            return False
        self._is_record_key_down = True
        self._inbox.put(KeyDown())
        return True
