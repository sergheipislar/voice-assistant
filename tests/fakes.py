"""Fakes for the ports, so core tests run without the system or real time (AD-11)."""

import queue
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from assistant.adapters.shared.whisper import model_cache_folder_name
from assistant.core.events import OutgoingEvent
from assistant.core.messages import InboxMessage, TimerFired
from assistant.core.settings import WhisperModelName


class ProcessEndedError(Exception):
    """Raised in place of `os._exit`, so a test sees the exit code the supervisor ends the process with."""

    def __init__(self, exit_code: int) -> None:
        self.exit_code = exit_code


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


def place_fake_model(model_folder: Path, model_name: WhisperModelName = "large-v3") -> None:
    """The model in the Hugging Face cache layout, with an empty `model.bin`: enough for the model-present check, not
    to load it."""
    repository_folder = model_folder / model_cache_folder_name(model_name)
    (repository_folder / "refs").mkdir(parents=True)
    (repository_folder / "refs" / "main").write_text("fake-commit")
    (repository_folder / "snapshots" / "fake-commit").mkdir(parents=True)
    (repository_folder / "snapshots" / "fake-commit" / "model.bin").touch()
