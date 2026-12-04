"""Interfaces the core owns and adapters implement (AD-1). Calls never block (AD-2)."""

from dataclasses import dataclass
from typing import Protocol


class ClockPort(Protocol):
    """Time and timers (AD-7). A due timer arrives on the inbox as `TimerFired(name, generation)`."""

    def now(self) -> float:
        """Seconds on a clock that only moves forward."""
        ...

    def schedule(self, name: str, at: float, generation: int) -> None:
        """Replaces any pending timer with the same name."""
        ...

    def cancel(self, name: str) -> None: ...


class MicrophonePort(Protocol):
    """Answers with `MicOpened` or `MicFailed`, then `SpeechSecond`s, then one `RecordingAudio` after `stop` (AD-8)."""

    def start(self, recording_number: int) -> None: ...

    def stop(self, recording_number: int) -> None: ...


class RecognizerPort(Protocol):
    """Whisper. Answers with `TextReady` or `TranscriptionFailed`, and posts `ModelLoaded` once (AD-8)."""

    def transcribe(self, recording_number: int, audio: bytes, language: str) -> None: ...


class DeliveryPort(Protocol):
    """Typing, Backspace and Enter, the focused window and the clipboard (AD-5)."""

    def read_focused_window(self, recording_number: int) -> None:
        """Answers with `FocusedWindow` at once, never behind typing."""
        ...

    def deliver(self, job_number: int, window: object, text: str) -> None:
        """Types only if `window` still has focus. Answers with `Delivered`, `WindowChanged` or `DeliveryFailed`."""
        ...

    def erase(self, job_number: int, window: object, character_count: int) -> None:
        """Presses Backspace `character_count` times, only if `window` still has focus. Answers like `deliver`."""
        ...

    def press_enter(self, job_number: int, window: object) -> None:
        """Presses Enter only if `window` still has focus. Answers like `deliver`."""
        ...

    def copy(self, text: str) -> None: ...


@dataclass(frozen=True)
class Ports:
    clock: ClockPort
    microphone: MicrophonePort
    recognizer: RecognizerPort
    delivery: DeliveryPort
