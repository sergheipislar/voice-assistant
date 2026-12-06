"""The `record_key` setting as Windows virtual keys, and which modifiers are held (AD-4). Free of Windows calls, so
its tests run on any system."""

import string
from collections.abc import Callable
from dataclasses import dataclass

from assistant.adapters.shared.settings_file import InvalidSettingsError

# Windows virtual-key codes, from WinUser.h.
VK_F1 = 0x70
MODIFIER_VIRTUAL_KEYS: dict[str, tuple[int, ...]] = {
    "ctrl": (0x11,),
    "shift": (0x10,),
    "alt": (0x12,),
    "super": (0x5B, 0x5C),
}
# Named as X names them on Ubuntu, so a `record_key` using only these names works on both systems.
VIRTUAL_KEYS_BY_NAME: dict[str, int] = {
    **{character: ord(character.upper()) for character in string.ascii_lowercase + string.digits},
    **{f"f{number}": VK_F1 + number - 1 for number in range(1, 25)},
    "space": 0x20,
    "tab": 0x09,
    "return": 0x0D,
    "escape": 0x1B,
    "backspace": 0x08,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "prior": 0x21,
    "next": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "pause": 0x13,
    "scroll_lock": 0x91,
    "print": 0x2C,
    "menu": 0x5D,
}


@dataclass(frozen=True)
class RecordKey:
    virtual_key: int
    modifiers: frozenset[str]


def parse_record_key(record_key: str) -> RecordKey:
    """Raises `InvalidSettingsError` when Windows has no key named that way."""
    *modifier_names, key_name = record_key.lower().split("+")
    virtual_key = VIRTUAL_KEYS_BY_NAME.get(key_name)
    if virtual_key is None:
        raise InvalidSettingsError(f"record_key: Windows has no key named {key_name!r}")
    return RecordKey(virtual_key, frozenset(modifier_names))


def held_modifiers(is_key_down: Callable[[int], bool]) -> frozenset[str]:
    """Num Lock and Caps Lock are not modifiers, so they never count (AD-4)."""
    held: set[str] = set()
    for modifier_name, virtual_keys in MODIFIER_VIRTUAL_KEYS.items():
        for virtual_key in virtual_keys:
            if is_key_down(virtual_key):
                held.add(modifier_name)
    return frozenset(held)
