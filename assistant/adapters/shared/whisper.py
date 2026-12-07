"""Speech recognition with faster-whisper in one worker thread: the model loads once, then recordings are
transcribed one at a time, in order (AD-8)."""

import logging
import queue
from dataclasses import dataclass
from pathlib import Path

import huggingface_hub
import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.utils import download_model as find_downloaded_model
from huggingface_hub.errors import LocalEntryNotFoundError

from assistant.core.messages import InboxMessage, ModelLoaded, TextReady, TranscriptionFailed
from assistant.core.settings import WhisperModelName

logger = logging.getLogger(__name__)

# The repository of each model, used for the download, the presence check and loading alike, so they never look in
# different folders; and the files faster-whisper's own `download_model` fetches.
MODEL_REPOSITORIES: dict[WhisperModelName, str] = {
    "large-v3": "Systran/faster-whisper-large-v3",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}
MODEL_FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]


def model_cache_folder_name(model_name: WhisperModelName) -> str:
    """The folder Hugging Face keeps the model's repository in, inside the model folder."""
    return "models--" + MODEL_REPOSITORIES[model_name].replace("/", "--")


def is_model_present(model_folder: Path, model_name: WhisperModelName) -> bool:
    try:
        snapshot_folder = find_downloaded_model(
            MODEL_REPOSITORIES[model_name], local_files_only=True, cache_dir=str(model_folder.expanduser())
        )
    except LocalEntryNotFoundError:
        return False
    # An interrupted download leaves the snapshot folder without the model itself.
    return (Path(snapshot_folder) / "model.bin").exists()


def download_model(model_folder: Path, model_name: WhisperModelName) -> None:
    """Downloads the model with Hugging Face's progress bar, which faster-whisper's own download hides."""
    huggingface_hub.snapshot_download(
        MODEL_REPOSITORIES[model_name], cache_dir=model_folder.expanduser(), allow_patterns=MODEL_FILES
    )


@dataclass(frozen=True)
class TranscriptionJob:
    recording_number: int
    audio: bytes
    language: str


class Whisper:
    def __init__(
        self,
        inbox: queue.Queue[InboxMessage],
        model_folder: Path,
        model_name: WhisperModelName,
        *,
        compute_type: str,
        cpu_threads: int,
    ) -> None:
        self._inbox = inbox
        self._model_folder = model_folder.expanduser()
        self._model_name = model_name
        self._compute_type = compute_type
        self._cpu_threads = cpu_threads
        self._jobs: queue.Queue[TranscriptionJob] = queue.Queue()

    def transcribe(self, recording_number: int, audio: bytes, language: str) -> None:
        self._jobs.put(TranscriptionJob(recording_number, audio, language))

    def run_forever(self) -> None:
        # Only from the model folder: the normal program never downloads anything (AD-12).
        model = WhisperModel(
            MODEL_REPOSITORIES[self._model_name],
            compute_type=self._compute_type,
            cpu_threads=self._cpu_threads,
            download_root=str(self._model_folder),
            local_files_only=True,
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
