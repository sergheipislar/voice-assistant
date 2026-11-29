"""Outgoing events: the core announces what happened, and each listener reads them from its own queue (AD-3)."""

import queue
from dataclasses import dataclass


@dataclass(frozen=True)
class OutgoingEvent:
    """Base of every event the core announces. Later stories add the events themselves."""


class EventAnnouncer:
    def __init__(self) -> None:
        self._listener_queues: list[queue.Queue[OutgoingEvent]] = []

    def subscribe(self) -> queue.Queue[OutgoingEvent]:
        """A new queue that receives every event announced from now on. Called only at wiring time, in `main.py`."""
        listener_queue: queue.Queue[OutgoingEvent] = queue.Queue()
        self._listener_queues.append(listener_queue)
        return listener_queue

    def announce(self, event: OutgoingEvent) -> None:
        for listener_queue in self._listener_queues:
            listener_queue.put(event)
