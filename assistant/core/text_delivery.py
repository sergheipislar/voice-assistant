"""Sends stopped recordings to Whisper one at a time and in order, each only after the previous one's delivery has
answered (AD-8). Types the text into the window focused at stop, or copies it when that can't be done (AD-5), or
runs the command it says (AD-6)."""

import logging
from collections import deque
from dataclasses import dataclass

from assistant.core.command_runner import CommandRunner, PendingEnter, PendingErase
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
    DeliveryResult,
    FocusedWindow,
    ModelLoaded,
    RecordingAudio,
    TextReady,
    TranscriptionFailed,
    WindowChanged,
)
from assistant.core.ports import Ports
from assistant.core.settings import Commands

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PendingText:
    window: object
    text: str


type PendingJob = PendingText | PendingErase | PendingEnter


class TextDelivery:
    def __init__(self, ports: Ports, events: EventAnnouncer, commands: Commands) -> None:
        self._recognizer = ports.recognizer
        self._delivery = ports.delivery
        self._events = events
        self._command_runner = CommandRunner(events, commands)
        self._is_model_loaded = False
        # Stopped recordings in the order Whisper gets them; the first one may be with Whisper or delivery now.
        self._line: deque[int] = deque()
        self._is_handling_a_recording = False
        self._audio: dict[int, bytes] = {}
        self._windows: dict[int, object] = {}
        self._job_number = 0
        self._jobs: dict[int, PendingJob] = {}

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
                recording_number = self._line.popleft()
                self._windows.pop(recording_number)
                self._events.announce(Error(message.reason))
                self._finish_recording()

    def handle_delivery_result(self, message: DeliveryResult) -> None:
        job = self._jobs.pop(message.job_number)
        if isinstance(message, DeliveryFailed):
            logger.warning("delivery failed: %s", message.reason)
        match job:
            case PendingText():
                self._text_job_answered(message, job)
            case PendingErase():
                self._command_runner.erase_answered(message)
            case PendingEnter():
                self._command_runner.enter_answered(message)
        self._finish_recording()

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
        if self._is_handling_a_recording or not self._line or not self._is_model_loaded:
            return
        recording_number = self._line[0]
        if not self._is_ready(recording_number):
            return
        self._is_handling_a_recording = True
        audio = self._audio.pop(recording_number)
        self._recognizer.transcribe(recording_number, audio, self._command_runner.language)
        self._events.announce(Working())

    def _finish_recording(self) -> None:
        self._is_handling_a_recording = False
        self._send_next_to_whisper()

    def _text_ready(self, text: str) -> None:
        recording_number = self._line.popleft()
        window = self._windows.pop(recording_number)
        if not text:
            self._events.announce(NothingHeard())
            self._finish_recording()
            return
        command = self._command_runner.match(text)
        if command is None:
            self._start_job(PendingText(window, text))
            return
        job = self._command_runner.run(command, window)
        if job is None:
            self._finish_recording()
            return
        self._start_job(job)

    def _start_job(self, job: PendingJob) -> None:
        self._job_number += 1
        self._jobs[self._job_number] = job
        match job:
            case PendingText():
                self._delivery.deliver(self._job_number, job.window, job.text)
            case PendingErase():
                self._delivery.erase(self._job_number, job.window, job.character_count)
            case PendingEnter():
                self._delivery.press_enter(self._job_number, job.window)

    def _text_job_answered(self, message: DeliveryResult, job: PendingText) -> None:
        match message:
            case Delivered():
                self._command_runner.text_typed(message.job_number, job.window, job.text)
                self._events.announce(TextTyped(job.text))
            case WindowChanged():
                self._command_runner.text_copied()
                self._delivery.copy(job.text)
                self._events.announce(CopiedWindowChanged(job.text))
            case DeliveryFailed():
                self._command_runner.text_copied()
                self._delivery.copy(job.text)
                self._events.announce(CopiedTypingFailed(job.text))
