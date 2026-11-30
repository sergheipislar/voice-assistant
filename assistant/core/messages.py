"""Inbox messages: the only way anything outside the core loop reaches the core (AD-2)."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class TimerFired:
    name: str
    # Which scheduling of this timer is due; an older one is stale (AD-7).
    generation: int


@dataclass(frozen=True)
class KeyDown:
    key: Literal["space", "pause"]


@dataclass(frozen=True)
class KeyUp:
    key: Literal["space", "pause"]


@dataclass(frozen=True)
class MicOpened:
    recording_number: int


@dataclass(frozen=True)
class SpeechSecond:
    recording_number: int


@dataclass(frozen=True)
class MicFailed:
    recording_number: int
    reason: str


@dataclass(frozen=True)
class RecordingAudio:
    recording_number: int
    # 16 kHz mono, 32-bit float samples; bytes keep the message immutable.
    audio: bytes


@dataclass(frozen=True)
class FocusedWindow:
    recording_number: int
    # Opaque to the core: only handed back in `deliver` (AD-5).
    window: object


@dataclass(frozen=True)
class ModelLoaded:
    pass


@dataclass(frozen=True)
class TextReady:
    recording_number: int
    text: str


@dataclass(frozen=True)
class TranscriptionFailed:
    recording_number: int
    reason: str


@dataclass(frozen=True)
class Delivered:
    job_number: int


@dataclass(frozen=True)
class WindowChanged:
    job_number: int


@dataclass(frozen=True)
class DeliveryFailed:
    job_number: int
    reason: str


type InboxMessage = (
    TimerFired
    | KeyDown
    | KeyUp
    | MicOpened
    | SpeechSecond
    | MicFailed
    | RecordingAudio
    | FocusedWindow
    | ModelLoaded
    | TextReady
    | TranscriptionFailed
    | Delivered
    | WindowChanged
    | DeliveryFailed
)
