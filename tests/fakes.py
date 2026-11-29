"""Fakes for the ports, so core tests run without the system or real time (AD-11)."""

import queue
from dataclasses import dataclass, field

from assistant.core.messages import InboxMessage, TimerFired


@dataclass
class FakeClock:
    """Stands in for the real clock: time moves only when a test moves it, and due timers go to the inbox then."""

    inbox: queue.Queue[InboxMessage]
    current_time: float = 0.0
    # Timer name -> (when it is due, its generation).
    pending: dict[str, tuple[float, int]] = field(default_factory=dict)

    def now(self) -> float:
        return self.current_time

    def schedule(self, name: str, at: float, generation: int) -> None:
        self.pending[name] = (at, generation)

    def cancel(self, name: str) -> None:
        self.pending.pop(name, None)

    def advance(self, seconds: float) -> None:
        self.current_time += seconds
        due_names = sorted((at, name) for name, (at, _) in self.pending.items() if at <= self.current_time)
        for _, name in due_names:
            _, generation = self.pending.pop(name)
            self.inbox.put(TimerFired(name, generation))
