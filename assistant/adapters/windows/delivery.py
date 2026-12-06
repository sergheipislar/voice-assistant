"""The Windows delivery worker: pastes text, presses Backspace and Enter, one job at a time and in order, each only if
the window focused at stop still has focus (AD-5)."""

import ctypes
import functools
import logging
import queue
import sys
from collections.abc import Callable
from ctypes import wintypes

from assistant.adapters.shared.delivery_jobs import CopyJob, DeliverJob, DeliveryJob, EnterJob, EraseJob
from assistant.core.messages import (
    Delivered,
    DeliveryFailed,
    DeliveryResult,
    FocusedWindow,
    InboxMessage,
    WindowChanged,
)

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

from assistant.adapters.windows.clipboard import put_on_clipboard  # noqa: E402
from assistant.adapters.windows.keys import press_key, press_paste  # noqa: E402

logger = logging.getLogger(__name__)

VK_BACK = 0x08
VK_RETURN = 0x0D

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.argtypes = ()
user32.GetForegroundWindow.restype = wintypes.HWND


def read_foreground_window() -> int | None:
    """The handle of the window in front, which has the keyboard focus, or None when no window has it."""
    window: int | None = user32.GetForegroundWindow()
    return window


def paste(text: str) -> None:
    # Pasted, never typed letter by letter: a window that lags reads typed letters late and gets the wrong ones (AD-5).
    put_on_clipboard(text)
    press_paste()


def copy_or_log(text: str) -> None:
    # Another program may hold the clipboard longer than the retries wait, such as Office or clipboard history.
    try:
        put_on_clipboard(text)
    except OSError as error:
        # Only Windows' reason: the text itself is logged only at debug level.
        logger.warning("copy to the clipboard failed: %s", error.strerror)


class WindowsDelivery:
    def __init__(self, inbox: queue.Queue[InboxMessage]) -> None:
        self._inbox = inbox
        self._jobs: queue.Queue[DeliveryJob] = queue.Queue()

    def read_focused_window(self, recording_number: int) -> None:
        # Read on the calling thread: one quick call, so it never waits behind typing (AD-5).
        self._inbox.put(FocusedWindow(recording_number, read_foreground_window()))

    def deliver(self, job_number: int, window: object, text: str) -> None:
        self._jobs.put(DeliverJob(job_number, window, text))

    def erase(self, job_number: int, window: object, character_count: int) -> None:
        self._jobs.put(EraseJob(job_number, window, character_count))

    def press_enter(self, job_number: int, window: object) -> None:
        self._jobs.put(EnterJob(job_number, window))

    def copy(self, text: str) -> None:
        self._jobs.put(CopyJob(text))

    def run_forever(self) -> None:
        while True:
            job = self._jobs.get()
            match job:
                case DeliverJob():
                    # Enter is pressed only by "send", so a line break never sends the text.
                    text = " ".join(job.text.splitlines())
                    paste_the_text = functools.partial(paste, text)
                    self._inbox.put(self._act_in_window(job.job_number, job.window, paste_the_text))
                case EraseJob():
                    press_backspaces = functools.partial(press_key, VK_BACK, job.character_count)
                    self._inbox.put(self._act_in_window(job.job_number, job.window, press_backspaces))
                case EnterJob():
                    press_enter = functools.partial(press_key, VK_RETURN, 1)
                    self._inbox.put(self._act_in_window(job.job_number, job.window, press_enter))
                case CopyJob():
                    copy_or_log(job.text)

    def _act_in_window(self, job_number: int, window: object, act: Callable[[], None]) -> DeliveryResult:
        # A missing window matches nothing (AD-5).
        if window is None or read_foreground_window() != window:
            return WindowChanged(job_number)
        try:
            act()
        except OSError as error:
            # Only Windows' reason: the text itself is logged only at debug level.
            return DeliveryFailed(job_number, f"Windows refused the key presses: {error.strerror}")
        return Delivered(job_number)
