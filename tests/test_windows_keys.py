"""The Windows keys module: its hook filter and health check fed key events and key states directly, then the real
hook in the desktop session (AD-4)."""

import queue
import sys
from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from assistant.core.messages import InboxMessage, KeyDown

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from pynput._util.win32 import SystemHook
from windows_desktop import needs_desktop

from assistant.adapters.windows import keys as keys_module
from assistant.adapters.windows.keys import KEY_IS_DOWN, KEY_WAS_PRESSED, LLKHF_INJECTED, WindowsKeys

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_SPACE = 0x20
# F24: no keyboard has it, so a test press of it does nothing in the window that has the focus.
VK_F24 = 0x87


@dataclass
class HookKeyEvent:
    """The fields of Windows' KBDLLHOOKSTRUCT that the filter reads, with Windows' names."""

    vkCode: int  # noqa: N815
    flags: int = 0


@pytest.fixture
def key_states(monkeypatch: pytest.MonkeyPatch) -> dict[int, int]:
    """Windows' key state as the keys module reads it, set by the test: every key up until a test sets it."""
    states: dict[int, int] = {}
    monkeypatch.setattr(keys_module, "read_key_state", lambda virtual_key: states.get(virtual_key, 0))
    return states


@pytest.fixture
def keys(inbox: queue.Queue[InboxMessage], key_states: dict[int, int]) -> Iterator[WindowsKeys]:
    windows_keys = WindowsKeys(inbox, "ctrl+f24")
    yield windows_keys
    windows_keys.release()


@pytest.fixture
def hook_installs(keys: WindowsKeys, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Each install of the hook the health check asks for, as its `is_record_key_down`."""
    installs: list[bool] = []
    monkeypatch.setattr(keys, "_install_hook", lambda is_record_key_down: installs.append(is_record_key_down))
    return installs


def is_blocked(keys: WindowsKeys, message: int, hook_event: HookKeyEvent) -> bool:
    try:
        keys._filter(message, hook_event)
    except SystemHook.SuppressException:
        return True
    return False


def taken_messages(inbox: queue.Queue[InboxMessage]) -> list[InboxMessage]:
    messages = []
    while not inbox.empty():
        messages.append(inbox.get_nowait())
    return messages


def test_a_press_gives_one_key_down_and_is_blocked_with_its_repeats_and_release(
    keys: WindowsKeys, inbox: queue.Queue[InboxMessage], key_states: dict[int, int]
) -> None:
    key_states[VK_CONTROL] = KEY_IS_DOWN
    record_key_press = HookKeyEvent(VK_F24)

    assert is_blocked(keys, WM_KEYDOWN, record_key_press)
    assert is_blocked(keys, WM_KEYDOWN, record_key_press)
    assert is_blocked(keys, WM_KEYUP, record_key_press)
    assert is_blocked(keys, WM_KEYDOWN, record_key_press)

    assert taken_messages(inbox) == [KeyDown(), KeyDown()]


@pytest.mark.parametrize(
    "keys_down",
    [
        pytest.param([], id="no-modifier"),
        pytest.param([VK_CONTROL, VK_SHIFT], id="ctrl-and-shift"),
        pytest.param([VK_SHIFT], id="shift-instead-of-ctrl"),
    ],
)
def test_the_record_key_with_other_modifiers_passes_with_its_release(
    keys: WindowsKeys, inbox: queue.Queue[InboxMessage], key_states: dict[int, int], keys_down: list[int]
) -> None:
    for virtual_key in keys_down:
        key_states[virtual_key] = KEY_IS_DOWN

    assert not is_blocked(keys, WM_KEYDOWN, HookKeyEvent(VK_F24))
    assert not is_blocked(keys, WM_KEYUP, HookKeyEvent(VK_F24))

    assert taken_messages(inbox) == []


@pytest.mark.parametrize(
    "hook_event",
    [
        pytest.param(HookKeyEvent(VK_F24, LLKHF_INJECTED), id="injected-record-key"),
        pytest.param(HookKeyEvent(VK_SPACE), id="another-key"),
    ],
)
def test_other_key_presses_pass_without_key_down(
    keys: WindowsKeys, inbox: queue.Queue[InboxMessage], key_states: dict[int, int], hook_event: HookKeyEvent
) -> None:
    key_states[VK_CONTROL] = KEY_IS_DOWN

    assert not is_blocked(keys, WM_KEYDOWN, hook_event)
    assert not is_blocked(keys, WM_KEYUP, hook_event)

    assert taken_messages(inbox) == []


@pytest.mark.parametrize(
    ("record_key_state", "keys_down", "expected_installs"),
    [
        pytest.param(0, [VK_CONTROL], [], id="hook-took-the-press"),
        pytest.param(KEY_IS_DOWN, [VK_CONTROL], [True], id="missed-press-still-held"),
        pytest.param(KEY_WAS_PRESSED, [VK_CONTROL], [False], id="missed-press-between-polls"),
        pytest.param(KEY_IS_DOWN, [VK_CONTROL, VK_SHIFT], [], id="other-modifiers-passed-on-purpose"),
    ],
)
def test_the_health_check_installs_the_hook_again_after_a_missed_press(
    keys: WindowsKeys,
    inbox: queue.Queue[InboxMessage],
    key_states: dict[int, int],
    hook_installs: list[bool],
    record_key_state: int,
    keys_down: list[int],
    expected_installs: list[bool],
) -> None:
    key_states[VK_F24] = record_key_state
    for virtual_key in keys_down:
        key_states[virtual_key] = KEY_IS_DOWN

    keys._check_for_missed_press()

    assert hook_installs == expected_installs
    assert taken_messages(inbox) == [KeyDown()] * len(expected_installs)


def test_a_missed_press_held_over_several_polls_counts_once(
    keys: WindowsKeys, inbox: queue.Queue[InboxMessage], key_states: dict[int, int], hook_installs: list[bool]
) -> None:
    key_states[VK_F24] = KEY_IS_DOWN
    key_states[VK_CONTROL] = KEY_IS_DOWN

    keys._check_for_missed_press()
    keys._check_for_missed_press()

    assert hook_installs == [True]
    assert taken_messages(inbox) == [KeyDown()]


@needs_desktop
def test_a_new_hook_forgets_the_old_ones_held_key(keys: WindowsKeys) -> None:
    keys._is_record_key_down = True

    keys._install_hook(is_record_key_down=False)

    assert keys._listener.is_alive()
    assert not keys._is_record_key_down


@needs_desktop
def test_release_removes_the_hook_for_good(keys: WindowsKeys) -> None:
    keys._install_hook(is_record_key_down=False)
    released_listener = keys._listener

    keys.release()
    released_listener.join()
    keys._install_hook(is_record_key_down=False)

    assert keys._listener is released_listener
    assert not released_listener.is_alive()
