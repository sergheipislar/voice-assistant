"""Sends stopped recordings to Whisper one at a time and in order (AD-8), then types the text into the window
focused at stop, or copies it when that can't be done (AD-5)."""

import logging
from collections import deque

from assistant.core.events import (
    CopiedTypingFailed,
    CopiedWindowChanged,
    Error,
    EventAnnouncer,
    ModelLoading,
    NothingHeard,
    TextTyped,
    Working,
)
from assistant.core.messages import (
    Delivered,
    DeliveryFailed,
    FocusedWindow,
    ModelLoaded,
    RecordingAudio,
    TextReady,
    TranscriptionFailed,
    WindowChanged,
)
from assistant.core.ports import Ports

logger = logging.getLogger(__name__)

# Switching languages comes with the commands (story 7).
LANGUAGE = "en"


class TextDelivery:
    def __init__(self, ports: Ports, events: EventAnnouncer) -> None:
        self._recognizer = ports.recognizer
        self._delivery = ports.delivery
        self._events = events
        self._is_model_loaded = False
        # Stopped recordings in the order Whisper gets them; the first one may be with Whisper now.
        self._line: deque[int] = deque()
        self._is_transcribing = False
        self._audio: dict[int, bytes] = {}
        self._windows: dict[int, object] = {}
        self._job_number = 0
        self._texts_being_typed: dict[int, str] = {}

    def wait_in_line(self, recording_number: int) -> None:
        self._line.append(recording_number)

    def handle(self, message: RecordingAudio | FocusedWindow | ModelLoaded | TextReady | TranscriptionFailed) -> None:
        match message:
            case RecordingAudio():
                self._audio_arrived(message)
            case FocusedWindow():
                self._windows[message.recording_number] = message.window
                self._part_arrived(message.recording_number)
            case ModelLoaded():
                self._is_model_loaded = True
                self._send_next_to_whisper()
            case TextReady():
                self._text_ready(message.text)
            case TranscriptionFailed():
                logger.warning("transcription failed: %s", message.reason)
                recording_number = self._take_first_off_line()
                self._windows.pop(recording_number)
                self._events.announce(Error(message.reason))
                self._send_next_to_whisper()

    def handle_typing_result(self, message: Delivered | WindowChanged | DeliveryFailed) -> None:
        text = self._texts_being_typed.pop(message.job_number)
        match message:
            case Delivered():
                self._events.announce(TextTyped(text))
            case WindowChanged():
                self._delivery.copy(text)
                self._events.announce(CopiedWindowChanged(text))
            case DeliveryFailed():
                logger.warning("typing failed: %s", message.reason)
                self._delivery.copy(text)
                self._events.announce(CopiedTypingFailed(text))

    def _audio_arrived(self, message: RecordingAudio) -> None:
        # A recording stopped before its microphone opened never joined the line (see `Recording.stop`).
        if message.recording_number not in self._line:
            logger.debug("ignored audio of recording %d, which is not in line", message.recording_number)
            return
        self._audio[message.recording_number] = message.audio
        self._part_arrived(message.recording_number)

    def _part_arrived(self, recording_number: int) -> None:
        if self._is_ready(recording_number) and not self._is_model_loaded:
            self._events.announce(ModelLoading())
        self._send_next_to_whisper()

    def _is_ready(self, recording_number: int) -> bool:
        return recording_number in self._audio and recording_number in self._windows

    def _send_next_to_whisper(self) -> None:
        if self._is_transcribing or not self._line or not self._is_model_loaded:
            return
        recording_number = self._line[0]
        if not self._is_ready(recording_number):
            return
        self._is_transcribing = True
        audio = self._audio.pop(recording_number)
        self._recognizer.transcribe(recording_number, audio, LANGUAGE)
        self._events.announce(Working())

    def _take_first_off_line(self) -> int:
        self._is_transcribing = False
        return self._line.popleft()

    def _text_ready(self, text: str) -> None:
        recording_number = self._take_first_off_line()
        window = self._windows.pop(recording_number)
        if text:
            self._job_number += 1
            self._texts_being_typed[self._job_number] = text
            self._delivery.deliver(self._job_number, window, text)
        else:
            self._events.announce(NothingHeard())
        self._send_next_to_whisper()
