"""Fakes for the ports, so core tests run without the system or real time (AD-11)."""

import queue
from dataclasses import dataclass, field
from typing import Protocol

from assistant.core.events import OutgoingEvent
from assistant.core.messages import InboxMessage, TimerFired


class Post(Protocol):
    def __call__(self, *messages: InboxMessage) -> None: ...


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


@dataclass
class FakeMicrophone:
    started: list[int] = field(default_factory=list)
    stopped: list[int] = field(default_factory=list)

    def start(self, recording_number: int) -> None:
        self.started.append(recording_number)

    def stop(self, recording_number: int) -> None:
        self.stopped.append(recording_number)


@dataclass(frozen=True)
class TranscribeCall:
    recording_number: int
    audio: bytes
    language: str


@dataclass
class FakeRecognizer:
    transcribed: list[TranscribeCall] = field(default_factory=list)

    def transcribe(self, recording_number: int, audio: bytes, language: str) -> None:
        self.transcribed.append(TranscribeCall(recording_number, audio, language))


@dataclass(frozen=True)
class DeliverCall:
    job_number: int
    window: object
    text: str


@dataclass(frozen=True)
class EraseCall:
    job_number: int
    window: object
    character_count: int


@dataclass(frozen=True)
class EnterCall:
    job_number: int
    window: object


@dataclass
class FakeDelivery:
    windows_read: list[int] = field(default_factory=list)
    delivered: list[DeliverCall] = field(default_factory=list)
    erased: list[EraseCall] = field(default_factory=list)
    enters: list[EnterCall] = field(default_factory=list)
    copied: list[str] = field(default_factory=list)

    def read_focused_window(self, recording_number: int) -> None:
        self.windows_read.append(recording_number)

    def deliver(self, job_number: int, window: object, text: str) -> None:
        self.delivered.append(DeliverCall(job_number, window, text))

    def erase(self, job_number: int, window: object, character_count: int) -> None:
        self.erased.append(EraseCall(job_number, window, character_count))

    def press_enter(self, job_number: int, window: object) -> None:
        self.enters.append(EnterCall(job_number, window))

    def copy(self, text: str) -> None:
        self.copied.append(text)


@dataclass
class FakeListener:
    """Reads the core's outgoing events from its own queue, as the pop-up or the beeps will (AD-3)."""

    events_queue: queue.Queue[OutgoingEvent]

    def take_events(self) -> list[OutgoingEvent]:
        events: list[OutgoingEvent] = []
        while not self.events_queue.empty():
            events.append(self.events_queue.get_nowait())
        return events
