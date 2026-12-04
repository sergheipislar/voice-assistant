"""Outgoing events: the core announces what happened, and each listener reads them from its own queue (AD-3)."""

import queue
from collections.abc import Callable
from dataclasses import dataclass

from assistant.core.command_phrases import Language


@dataclass(frozen=True)
class OutgoingEvent:
    """Base of every event the core announces."""


@dataclass(frozen=True)
class FinalEvent(OutgoingEvent):
    """The last word on a recording: the pop-up shows it, then fades after `popup_seconds`."""


@dataclass(frozen=True)
class RecordingStarted(OutgoingEvent):
    pass


@dataclass(frozen=True)
class RecordingLoudness(OutgoingEvent):
    loudness: float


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
class TextTyped(FinalEvent):
    text: str


@dataclass(frozen=True)
class NothingHeard(FinalEvent):
    pass


@dataclass(frozen=True)
class CopiedWindowChanged(FinalEvent):
    text: str


@dataclass(frozen=True)
class CopiedTypingFailed(FinalEvent):
    text: str


@dataclass(frozen=True)
class Error(FinalEvent):
    reason: str


@dataclass(frozen=True)
class Sent(FinalEvent):
    pass


@dataclass(frozen=True)
class UndoDone(FinalEvent):
    pass


@dataclass(frozen=True)
class LanguageChanged(FinalEvent):
    language: Language


@dataclass(frozen=True)
class UndoRefused(FinalEvent):
    reason: str


@dataclass(frozen=True)
class SendRefused(FinalEvent):
    reason: str


@dataclass(frozen=True)
class PopupHide(OutgoingEvent):
    pass


class EventAnnouncer:
    def __init__(self) -> None:
        self._listener_queues: list[queue.Queue[OutgoingEvent]] = []
        self._core_thread_listeners: list[Callable[[OutgoingEvent], None]] = []

    def subscribe(self) -> queue.Queue[OutgoingEvent]:
        """A new queue that receives every event announced from now on. Called only at wiring time, in `main.py`."""
        listener_queue: queue.Queue[OutgoingEvent] = queue.Queue()
        self._listener_queues.append(listener_queue)
        return listener_queue

    def subscribe_on_core_thread(self, listener: Callable[[OutgoingEvent], None]) -> None:
        """For a core part that must see every event on the core thread, such as the pop-up fade (AD-7)."""
        self._core_thread_listeners.append(listener)

    def announce(self, event: OutgoingEvent) -> None:
        for listener in self._core_thread_listeners:
            listener(event)
        for listener_queue in self._listener_queues:
            listener_queue.put(event)
