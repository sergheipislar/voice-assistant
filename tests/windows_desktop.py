"""Whether the tests run in the desktop session of the user logged in on the screen, which the keyboard hook, typing
and the pop-up need. A remote login runs without a desktop (docs/windows-vm.md)."""

import ctypes
import sys
from ctypes import wintypes

import pytest

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

UOI_FLAGS = 1
WSF_VISIBLE = 0x0001


class UserObjectFlags(ctypes.Structure):
    # Windows' USEROBJECTFLAGS.
    _fields_ = [("inherit", wintypes.BOOL), ("reserved", wintypes.BOOL), ("flags", wintypes.DWORD)]


def has_desktop() -> bool:
    """Whether this process's window station is the one shown on the screen."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetProcessWindowStation.restype = wintypes.HANDLE
    user32.GetUserObjectInformationW.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )
    user32.GetUserObjectInformationW.restype = wintypes.BOOL
    window_station = user32.GetProcessWindowStation()
    station_flags = UserObjectFlags()
    is_read = user32.GetUserObjectInformationW(
        window_station, UOI_FLAGS, ctypes.byref(station_flags), ctypes.sizeof(station_flags), None
    )
    if not is_read:
        raise ctypes.WinError(ctypes.get_last_error())
    return bool(station_flags.flags & WSF_VISIBLE)


needs_desktop = pytest.mark.skipif(not has_desktop(), reason="needs the desktop session of the user on the screen")
