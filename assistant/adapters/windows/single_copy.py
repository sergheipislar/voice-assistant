"""Only one copy of the program runs per user session (AD-10)."""

import ctypes
import sys
from ctypes import wintypes

from assistant.adapters.shared.settings_file import CannotRunError

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

ERROR_ALREADY_EXISTS = 183
# "Local\" keeps the name to this user session.
MUTEX_NAME = "Local\\voice-assistant"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.CreateMutexW.restype = wintypes.HANDLE


def hold_single_copy_lock() -> None:
    """Raises `CannotRunError` when another copy holds the lock."""
    # Cleared first, so an older error code can't pass for "already exists".
    ctypes.set_last_error(0)
    # Never closed: Windows closes the handle when the process ends, even in a crash.
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if mutex is None:
        raise CannotRunError(f"the single-copy lock failed: {ctypes.FormatError(ctypes.get_last_error())}")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        raise CannotRunError("already running")
