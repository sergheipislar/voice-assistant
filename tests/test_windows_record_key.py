"""The recording key read as Windows virtual keys, and the modifier match, on any system (AD-4)."""

import pytest

from assistant.adapters.shared.settings_file import InvalidSettingsError
from assistant.adapters.windows.record_key import RecordKey, held_modifiers, parse_record_key

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_RWIN = 0x5C
VK_NUMLOCK = 0x90


@pytest.mark.parametrize(
    ("record_key", "expected"),
    [
        pytest.param("ctrl+space", RecordKey(0x20, frozenset({"ctrl"})), id="default"),
        pytest.param("CTRL+Alt+r", RecordKey(ord("R"), frozenset({"ctrl", "alt"})), id="any-case"),
        pytest.param("shift+7", RecordKey(ord("7"), frozenset({"shift"})), id="digit"),
        pytest.param("f9", RecordKey(0x78, frozenset()), id="function-key-alone"),
        pytest.param("super+Scroll_Lock", RecordKey(0x91, frozenset({"super"})), id="x-key-name"),
    ],
)
def test_record_key_is_read_as_a_windows_virtual_key(record_key: str, expected: RecordKey) -> None:
    assert parse_record_key(record_key) == expected


def test_unknown_key_name_is_rejected_naming_it() -> None:
    with pytest.raises(InvalidSettingsError, match="nosuchkey"):
        parse_record_key("ctrl+nosuchkey")


@pytest.mark.parametrize(
    ("keys_down", "expected_modifiers"),
    [
        pytest.param(set(), frozenset(), id="none"),
        pytest.param({VK_CONTROL, VK_SHIFT}, frozenset({"ctrl", "shift"}), id="ctrl-and-shift"),
        pytest.param({VK_MENU}, frozenset({"alt"}), id="alt"),
        pytest.param({VK_RWIN}, frozenset({"super"}), id="right-windows-key"),
        pytest.param({VK_CAPITAL, VK_NUMLOCK}, frozenset(), id="locks-are-not-modifiers"),
    ],
)
def test_held_modifiers(keys_down: set[int], expected_modifiers: frozenset[str]) -> None:
    assert held_modifiers(keys_down.__contains__) == expected_modifiers


@pytest.mark.parametrize(
    ("keys_down", "is_match"),
    [
        pytest.param({VK_CONTROL}, True, id="exactly-ctrl"),
        pytest.param({VK_CONTROL, VK_NUMLOCK, VK_CAPITAL}, True, id="ctrl-with-locks-on"),
        pytest.param({VK_CONTROL, VK_SHIFT}, False, id="ctrl-and-shift"),
        pytest.param(set(), False, id="no-modifier"),
    ],
)
def test_only_the_exact_modifiers_match_the_recording_key(keys_down: set[int], is_match: bool) -> None:
    record_key = parse_record_key("ctrl+space")

    assert (held_modifiers(keys_down.__contains__) == record_key.modifiers) is is_match
