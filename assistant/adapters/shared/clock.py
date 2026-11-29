"""The real clock: its own thread posts `TimerFired` to the inbox when a timer is due (AD-7)."""

import queue
import threading
import time

from assistant.core.messages import InboxMessage, TimerFired


class RealClock:
    def __init__(self, inbox: queue.Queue[InboxMessage]) -> None:
        self._inbox = inbox
        # Timer name -> (when it is due, its generation).
        self._pending: dict[str, tuple[float, int]] = {}
        # Wakes the clock thread whenever a timer is scheduled or cancelled.
        self._timers_changed = threading.Condition()

    def now(self) -> float:
        return time.monotonic()

    def schedule(self, name: str, at: float, generation: int) -> None:
        with self._timers_changed:
            self._pending[name] = (at, generation)
            self._timers_changed.notify()

    def cancel(self, name: str) -> None:
        with self._timers_changed:
            self._pending.pop(name, None)
            self._timers_changed.notify()

    def run_forever(self) -> None:
        with self._timers_changed:
            while True:
                self._post_due_timers()
                self._timers_changed.wait(timeout=self._seconds_until_next_timer())

    def _post_due_timers(self) -> None:
        now = self.now()
        due_names = sorted((at, name) for name, (at, _) in self._pending.items() if at <= now)
        for _, name in due_names:
            _, generation = self._pending.pop(name)
            self._inbox.put(TimerFired(name, generation))

    def _seconds_until_next_timer(self) -> float | None:
        if not self._pending:
            return None
        next_due = min(at for at, _ in self._pending.values())
        return max(0.0, next_due - self.now())
