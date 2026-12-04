"""The Ubuntu delivery worker: types English text and pastes any other, presses Backspace and Enter, one job at a
time and in order, each only if the window focused at stop still has focus (AD-5)."""

import functools
import queue
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

# Two threads share the window connection: the core reads the window at stop, the worker before acting.
import Xlib.threaded  # noqa: F401
from Xlib import Xatom, display

from assistant.adapters.ubuntu.clipboard import UbuntuClipboard
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.core.messages import (
    Delivered,
    DeliveryFailed,
    DeliveryResult,
    FocusedWindow,
    InboxMessage,
    WindowChanged,
)


@dataclass(frozen=True)
class DeliverJob:
    job_number: int
    window: object
    text: str


@dataclass(frozen=True)
class EraseJob:
    job_number: int
    window: object
    character_count: int


@dataclass(frozen=True)
class EnterJob:
    job_number: int
    window: object


@dataclass(frozen=True)
class CopyJob:
    text: str


type DeliveryJob = DeliverJob | EraseJob | EnterJob | CopyJob


def read_focused_window_id(connection: display.Display) -> int | None:
    """The id of the active top-level window, or None when no window is active."""
    root = connection.screen().root
    active_window = root.get_full_property(connection.intern_atom("_NET_ACTIVE_WINDOW"), Xatom.WINDOW)
    # With no active window, the window manager sets 0 or leaves the property out.
    if active_window is None or len(active_window.value) == 0:
        return None
    window_id = int(active_window.value[0])
    return None if window_id == 0 else window_id


class UbuntuDelivery:
    def __init__(self, inbox: queue.Queue[InboxMessage], keys: UbuntuKeys, clipboard: UbuntuClipboard) -> None:
        self._inbox = inbox
        self._keys = keys
        self._clipboard = clipboard
        self._display = display.Display()
        self._jobs: queue.Queue[DeliveryJob] = queue.Queue()

    def read_focused_window(self, recording_number: int) -> None:
        # Read on the calling thread: one property read, so it never waits behind typing (AD-5).
        window_id = read_focused_window_id(self._display)
        self._inbox.put(FocusedWindow(recording_number, window_id))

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
                    type_or_paste = functools.partial(self._type_or_paste, text)
                    self._inbox.put(self._act_in_window(job.job_number, job.window, type_or_paste))
                case EraseJob():
                    press_backspaces = functools.partial(self._keys.press_key, "BackSpace", job.character_count)
                    self._inbox.put(self._act_in_window(job.job_number, job.window, press_backspaces))
                case EnterJob():
                    press_enter = functools.partial(self._keys.press_key, "Return", 1)
                    self._inbox.put(self._act_in_window(job.job_number, job.window, press_enter))
                case CopyJob():
                    self._clipboard.put(job.text)

    def _act_in_window(self, job_number: int, window: object, act: Callable[[], None]) -> DeliveryResult:
        # A missing window matches nothing (AD-5).
        if window is None or read_focused_window_id(self._display) != window:
            return WindowChanged(job_number)
        try:
            act()
        except subprocess.CalledProcessError as error:
            # Not the error itself: its command line holds the text, which is logged only at debug level.
            return DeliveryFailed(job_number, f"xdotool exited with code {error.returncode}")
        return Delivered(job_number)

    def _type_or_paste(self, text: str) -> None:
        # Only English is typed directly; other letters are pasted (AD-5).
        if text.isascii():
            self._keys.type_text(text)
            return
        self._clipboard.put(text)
        self._keys.press_paste()
