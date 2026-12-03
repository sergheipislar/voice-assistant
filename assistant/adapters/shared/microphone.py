"""The microphone: records each numbered recording with its own input stream and reports every second of speech
the Silero detector hears (AD-8)."""

import queue
from dataclasses import dataclass
from typing import Any

import numpy as np
import sounddevice as sd
from faster_whisper.vad import VadOptions, get_speech_timestamps

from assistant.core.messages import (
    InboxMessage,
    LoudnessMeasured,
    MicFailed,
    MicOpened,
    RecordingAudio,
    SpeechSecond,
)

SAMPLE_RATE = 16000
# About 0.1 s per block, so a stop loses little of the end.
BLOCK_SAMPLES = 1600
BYTES_PER_SECOND = SAMPLE_RATE * np.dtype(np.float32).itemsize


@dataclass(frozen=True)
class StartRequested:
    recording_number: int


@dataclass(frozen=True)
class StopRequested:
    recording_number: int


@dataclass(frozen=True)
class BlockRecorded:
    # 32-bit float samples; bytes keep the block immutable between threads.
    samples: bytes


type MicrophoneRequest = StartRequested | StopRequested | BlockRecorded


def has_speech(one_second: bytes) -> bool:
    samples = np.frombuffer(one_second, np.float32)
    speech_parts = get_speech_timestamps(samples, VadOptions())
    return len(speech_parts) > 0


def loudness_of(block: bytes) -> float:
    samples = np.frombuffer(block, np.float32)
    return float(np.sqrt(np.mean(np.square(samples))))


class Microphone:
    def __init__(self, inbox: queue.Queue[InboxMessage]) -> None:
        self._inbox = inbox
        self._requests: queue.Queue[MicrophoneRequest] = queue.Queue()

    def start(self, recording_number: int) -> None:
        self._requests.put(StartRequested(recording_number))

    def stop(self, recording_number: int) -> None:
        self._requests.put(StopRequested(recording_number))

    def run_forever(self) -> None:
        while True:
            request = self._requests.get()
            # A stop or a late block with no open recording: the stream failed to open, or has just closed.
            if isinstance(request, StartRequested):
                self._record(request.recording_number)

    def _record(self, recording_number: int) -> None:
        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCK_SAMPLES,
                callback=self._block_recorded,
            )
            stream.start()
        except sd.PortAudioError as error:
            self._inbox.put(MicFailed(recording_number, str(error)))
            return
        self._inbox.put(MicOpened(recording_number))
        audio = self._gather_until_stop(recording_number)
        stream.close()
        self._inbox.put(RecordingAudio(recording_number, audio))

    def _gather_until_stop(self, recording_number: int) -> bytes:
        audio = bytearray()
        checked_seconds = 0
        while True:
            match self._requests.get():
                case BlockRecorded(samples):
                    audio += samples
                    self._inbox.put(LoudnessMeasured(recording_number, loudness_of(samples)))
                case StopRequested():
                    return bytes(audio)
            next_second_end = (checked_seconds + 1) * BYTES_PER_SECOND
            if len(audio) < next_second_end:
                continue
            one_second = bytes(audio[next_second_end - BYTES_PER_SECOND : next_second_end])
            checked_seconds += 1
            if has_speech(one_second):
                self._inbox.put(SpeechSecond(recording_number))

    def _block_recorded(self, block: np.ndarray[Any, Any], frame_count: int, stream_time: Any, status: Any) -> None:
        # Runs on PortAudio's own thread, so it only hands the block over.
        self._requests.put(BlockRecorded(block[:, 0].tobytes()))
