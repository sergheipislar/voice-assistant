"""Only one copy of the program runs per user session (AD-10)."""

import fcntl
import os
import sys
from pathlib import Path

from assistant.adapters.shared.settings_file import CannotRunError

# mypy checks the rest of this module only on Linux: Windows has no `flock`.
assert sys.platform == "linux"


def hold_single_copy_lock() -> None:
    """Raises `CannotRunError` when another copy holds the lock."""
    lock_path = Path(os.environ["XDG_RUNTIME_DIR"]) / "voice-assistant.lock"
    # Never closed: the system releases the lock when the process ends, even in a crash.
    lock_file_descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock_file_descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise CannotRunError("already running") from None
