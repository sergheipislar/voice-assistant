"""Speech recognition with faster-whisper in one worker thread: the model loads once, then recordings are
transcribed one at a time, in order (AD-8)."""

import logging
import queue
from dataclasses import dataclass

import numpy as np
from faster_whisper import WhisperModel

from assistant.core.messages import InboxMessage, ModelLoaded, TextReady, TranscriptionFailed

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TranscriptionJob:
    recording_number: int
    audio: bytes
    language: str


class Whisper:
    def __init__(self, inbox: queue.Queue[InboxMessage], model_name: str, compute_type: str, cpu_threads: int) -> None:
        self._inbox = inbox
        self._model_name = model_name
        self._compute_type = compute_type
        self._cpu_threads = cpu_threads
        self._jobs: queue.Queue[TranscriptionJob] = queue.Queue()

    def transcribe(self, recording_number: int, audio: bytes, language: str) -> None:
        self._jobs.put(TranscriptionJob(recording_number, audio, language))

    def run_forever(self) -> None:
        # Only from the Hugging Face cache: the normal program never downloads anything (AD-12).
        model = WhisperModel(
            self._model_name, compute_type=self._compute_type, cpu_threads=self._cpu_threads, local_files_only=True
        )
        self._inbox.put(ModelLoaded())
        while True:
            job = self._jobs.get()
            self._inbox.put(self._answer(model, job))

    def _answer(self, model: WhisperModel, job: TranscriptionJob) -> TextReady | TranscriptionFailed:
        samples = np.frombuffer(job.audio, np.float32)
        try:
            # Without voice detection Whisper invents text such as "Thank you." for silence or an accidental tap.
            segments, _ = model.transcribe(samples, vad_filter=True, language=job.language)
            # Segments are a lazy generator: the actual recognition runs while they are joined.
            heard_text = "".join(segment.text for segment in segments).strip()
        except Exception as error:
            logger.warning("transcription of recording %d failed", job.recording_number, exc_info=True)
            return TranscriptionFailed(job.recording_number, str(error))
        logger.debug("recording %d heard as %r", job.recording_number, heard_text)
        return TextReady(job.recording_number, heard_text)
