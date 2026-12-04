"""Inbox messages: the only way anything outside the core loop reaches the core (AD-2)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TimerFired:
    name: str
    # Which scheduling of this timer is due; an older one is stale (AD-7).
    generation: int


@dataclass(frozen=True)
class KeyDown:
    """One press of the recording key; its release is not reported (AD-4)."""


@dataclass(frozen=True)
class MicOpened:
    recording_number: int


@dataclass(frozen=True)
class SpeechSecond:
    recording_number: int


@dataclass(frozen=True)
class LoudnessMeasured:
    recording_number: int
    # Root mean square of one 0.1 s block of samples, from 0 to 1.
    loudness: float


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


type DeliveryResult = Delivered | WindowChanged | DeliveryFailed

type InboxMessage = (
    TimerFired
    | KeyDown
    | MicOpened
    | SpeechSecond
    | LoudnessMeasured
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
