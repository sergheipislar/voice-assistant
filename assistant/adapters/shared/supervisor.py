"""The only code that ends the process (AD-12). Any thread, signal handler or exception hook asks it to stop; the
stop itself runs on the main thread, once the pop-up's main loop has ended."""

import logging
import os
import queue
import sys
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn

from assistant.adapters.shared.settings_file import CannotRunError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StopRequest:
    code: int
    reason: str
    traceback_text: str = ""


def stop_request_for(error: BaseException) -> StopRequest:
    """Exit code 2 for a failure a restart can't fix, 1 for any other exception (AD-12)."""
    if isinstance(error, CannotRunError):
        return StopRequest(2, str(error))
    crash_reason = "".join(traceback.format_exception_only(error)).strip()
    return StopRequest(1, crash_reason, "".join(traceback.format_exception(error)))


class Supervisor:
    def __init__(self) -> None:
        self._stop_requests: queue.Queue[StopRequest] = queue.Queue()
        self._release_keys: Callable[[], None] | None = None

    def request_stop(self, code: int, reason: str) -> None:
        self._stop_requests.put(StopRequest(code, reason))

    def request_stop_for(self, error: BaseException) -> None:
        self._stop_requests.put(stop_request_for(error))

    def is_stop_requested(self) -> bool:
        return not self._stop_requests.empty()

    def install_thread_exception_hook(self) -> None:
        threading.excepthook = self._on_thread_exception

    def release_keys_when_stopping(self, release_keys: Callable[[], None]) -> None:
        self._release_keys = release_keys

    def stop(self, show_reason: Callable[[str], None]) -> NoReturn:
        """Ends the process with the first stop asked for, at once, without waiting for any thread."""
        stop_request = self._stop_requests.get_nowait()
        try:
            if self._release_keys is not None:
                self._release_keys()
            report = f"{stop_request.reason}\n{stop_request.traceback_text}".strip()
            log_level = logging.INFO if stop_request.code == 0 else logging.ERROR
            logger.log(log_level, "stopping with exit code %d: %s", stop_request.code, report)
            print(report, file=sys.stderr, flush=True)
            if stop_request.code != 0:
                show_reason(stop_request.reason)
        finally:
            os._exit(stop_request.code)

    def _on_thread_exception(self, hook_arguments: threading.ExceptHookArgs) -> None:
        # The type allows `None`, but a thread's uncaught exception always has a value.
        if hook_arguments.exc_value is not None:
            self.request_stop_for(hook_arguments.exc_value)
