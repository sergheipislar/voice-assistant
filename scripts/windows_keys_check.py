"""Step 6 of docs/windows-check.md (check 6 of story 9): does the keyboard hook see key presses and block the
recording key, and does Windows' Unicode key input type any letter into the focused window? Borrows pynput for the
hook without adding it to the project: `uv run --with pynput==1.8.2 python scripts/windows_keys_check.py`."""

import ctypes
import sys
import time
from ctypes import wintypes
from typing import Any

from pynput import keyboard

# mypy checks the rest of this file only with `--platform win32`.
if sys.platform != "win32":
    sys.exit("This check runs only on Windows.")

EXPECTED_PRESSES = 20
TYPED_TEXT = "ș ț ă привет"
TARGET_WINDOWS = ["Notepad", "GitHub Copilot's command-line tool in the terminal"]
SECONDS_TO_CLICK_TARGET = 5

KEY_DOWN_MESSAGES = {0x0100, 0x0104}  # WM_KEYDOWN, WM_SYSKEYDOWN
VK_CONTROL = 0x11
KEY_IS_DOWN = 0x8000
VK_SPACE = 0x20
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

user32 = ctypes.WinDLL("user32", use_last_error=True)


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


def stop_at_escape(key: object) -> bool:
    is_escape: bool = key == keyboard.Key.esc
    return not is_escape


def count_presses_until_escape() -> int:
    presses = 0

    def on_press(key: object) -> bool:
        nonlocal presses
        is_listening = stop_at_escape(key)
        if is_listening:
            presses += 1
        return is_listening

    with keyboard.Listener(on_press=on_press) as listener:
        listener.join()
    return presses


def block_ctrl_space_until_escape() -> int:
    blocked_presses = 0

    def filter_event(message: int, event: Any) -> bool:
        nonlocal blocked_presses
        if event.vkCode != VK_SPACE or not user32.GetAsyncKeyState(VK_CONTROL) & KEY_IS_DOWN:
            return True
        if message in KEY_DOWN_MESSAGES:
            blocked_presses += 1
        # Keeps the key from every window; pynput ends this call with an exception.
        listener.suppress_event()
        return True

    listener = keyboard.Listener(on_press=stop_at_escape, win32_event_filter=filter_event)
    with listener:
        listener.join()
    return blocked_presses


def unicode_key_event(code_unit: int, flags: int) -> InputEvent:
    key = KeyboardInput(virtual_key=0, scan_code=code_unit, flags=KEYEVENTF_UNICODE | flags)
    return InputEvent(type=INPUT_KEYBOARD, union=InputUnion(keyboard=key))


def unicode_key_events(text: str) -> list[InputEvent]:
    code_units = memoryview(text.encode("utf-16-le")).cast("H")
    events = []
    for code_unit in code_units:
        events.append(unicode_key_event(code_unit, 0))
        events.append(unicode_key_event(code_unit, KEYEVENTF_KEYUP))
    return events


def send_input(events: list[InputEvent]) -> int:
    event_array = (InputEvent * len(events))(*events)
    sent_count: int = user32.SendInput(len(events), event_array, ctypes.sizeof(InputEvent))
    return sent_count


def main() -> None:
    input(f"(a) Press Enter, click into Notepad, tap the space bar exactly {EXPECTED_PRESSES} times, then press Esc. ")
    presses = count_presses_until_escape()
    verdict = "pass" if presses == EXPECTED_PRESSES else "FAIL"
    report = [f"(a) key presses seen: {presses} of {EXPECTED_PRESSES}: {verdict}"]
    input("\n(b) Press Enter, then in Notepad type a, press Ctrl+Space 3 times, type b, then press Esc. ")
    report.append(f"(b) Ctrl+Space presses blocked: {block_ctrl_space_until_escape()} of 3")
    events = unicode_key_events(TYPED_TEXT)
    for target_window in TARGET_WINDOWS:
        input(f"\n(c) Press Enter, then within {SECONDS_TO_CLICK_TARGET} s click into {target_window}. ")
        time.sleep(SECONDS_TO_CLICK_TARGET)
        sent_count = send_input(events)
        typing_line = f"(c) {target_window}: sent {sent_count} of {len(events)} key events"
        if sent_count < len(events):
            typing_line += f", {ctypes.FormatError(ctypes.get_last_error())}"
        report.append(typing_line)
    print("\n== voice-assistant keys check ==\n" + "\n".join(report))


if __name__ == "__main__":
    main()
