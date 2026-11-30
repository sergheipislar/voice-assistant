"""Outgoing events: the core announces what happened, and each listener reads them from its own queue (AD-3)."""

import queue
from dataclasses import dataclass


@dataclass(frozen=True)
class OutgoingEvent:
    """Base of every event the core announces."""


@dataclass(frozen=True)
class RecordingStarted(OutgoingEvent):
    pass


@dataclass(frozen=True)
class RecordingStopped(OutgoingEvent):
    pass


@dataclass(frozen=True)
class CutOff(OutgoingEvent):
    """The recording reached its length cap and was stopped."""


@dataclass(frozen=True)
class ModelLoading(OutgoingEvent):
    pass


@dataclass(frozen=True)
class Working(OutgoingEvent):
    pass


@dataclass(frozen=True)
class TextTyped(OutgoingEvent):
    text: str


@dataclass(frozen=True)
class NothingHeard(OutgoingEvent):
    pass


@dataclass(frozen=True)
class CopiedWindowChanged(OutgoingEvent):
    text: str


@dataclass(frozen=True)
class CopiedTypingFailed(OutgoingEvent):
    text: str


@dataclass(frozen=True)
class Error(OutgoingEvent):
    reason: str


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
