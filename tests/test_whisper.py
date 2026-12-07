"""The Whisper adapter with faster-whisper's model replaced by a fake."""

import queue
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest
from fakes import place_fake_model

from assistant.adapters.shared import whisper
from assistant.adapters.shared.microphone import SAMPLE_RATE
from assistant.adapters.shared.whisper import MODEL_REPOSITORIES, Whisper, is_model_present
from assistant.core.messages import InboxMessage, ModelLoaded, TextReady, TranscriptionFailed
from assistant.core.settings import WhisperModelName

SECONDS_TO_WAIT = 10.0
ONE_SECOND_OF_AUDIO = np.zeros(SAMPLE_RATE, dtype=np.float32).tobytes()


@dataclass(frozen=True)
class FakeSegment:
    text: str


@dataclass(frozen=True)
class ModelOptions:
    model_name: str
    compute_type: str
    cpu_threads: int
    download_root: str
    local_files_only: bool


@dataclass
class FakeWhisperModel:
    """Hears the set segments for each job in turn; an exception in their place makes that job fail."""

    options: ModelOptions
    answers: Iterator[list[str] | Exception]
    languages_heard: list[str] = field(default_factory=list)

    def transcribe(self, audio: np.ndarray, vad_filter: bool, language: str) -> tuple[Iterator[FakeSegment], None]:
        assert vad_filter
        assert audio.dtype == np.float32
        self.languages_heard.append(language)
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return iter([FakeSegment(text) for text in answer]), None


def start_whisper(
    inbox: queue.Queue[InboxMessage],
    monkeypatch: pytest.MonkeyPatch,
    answers: list[list[str] | Exception],
    model_name: WhisperModelName = "large-v3",
) -> tuple[Whisper, list[FakeWhisperModel]]:
    built_models: list[FakeWhisperModel] = []

    def build_fake_model(
        model_name: str, compute_type: str, cpu_threads: int, download_root: str, local_files_only: bool
    ) -> FakeWhisperModel:
        options = ModelOptions(model_name, compute_type, cpu_threads, download_root, local_files_only)
        built_models.append(FakeWhisperModel(options, iter(answers)))
        return built_models[-1]

    monkeypatch.setattr(whisper, "WhisperModel", build_fake_model)
    the_whisper = Whisper(inbox, Path("/models"), model_name, compute_type="int8", cpu_threads=8)
    whisper_thread = threading.Thread(target=the_whisper.run_forever, name="whisper", daemon=True)
    whisper_thread.start()
    return the_whisper, built_models


@pytest.mark.parametrize("model_name", ["large-v3", "large-v3-turbo"])
def test_loads_the_model_once_then_hears_the_given_language_and_trims_the_text(
    inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch, model_name: WhisperModelName
) -> None:
    the_whisper, built_models = start_whisper(inbox, monkeypatch, answers=[[" Bună", " ziua. "]], model_name=model_name)

    the_whisper.transcribe(1, ONE_SECOND_OF_AUDIO, "ro")

    assert inbox.get(timeout=SECONDS_TO_WAIT) == ModelLoaded()
    assert inbox.get(timeout=SECONDS_TO_WAIT) == TextReady(1, "Bună ziua.")
    [model] = built_models
    model_repository = MODEL_REPOSITORIES[model_name]
    assert model.options == ModelOptions(model_repository, "int8", 8, str(Path("/models")), local_files_only=True)
    assert model.languages_heard == ["ro"]


def test_a_failed_job_is_reported_and_the_next_job_still_runs(
    inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    the_whisper, _ = start_whisper(inbox, monkeypatch, answers=[RuntimeError("out of memory"), [" Hello."]])

    the_whisper.transcribe(1, ONE_SECOND_OF_AUDIO, "en")
    the_whisper.transcribe(2, ONE_SECOND_OF_AUDIO, "en")

    assert inbox.get(timeout=SECONDS_TO_WAIT) == ModelLoaded()
    assert inbox.get(timeout=SECONDS_TO_WAIT) == TranscriptionFailed(1, "out of memory")
    assert inbox.get(timeout=SECONDS_TO_WAIT) == TextReady(2, "Hello.")


@pytest.mark.parametrize("model_name", ["large-v3", "large-v3-turbo"])
def test_the_model_is_present_only_once_its_folder_holds_it(tmp_path: Path, model_name: WhisperModelName) -> None:
    assert not is_model_present(tmp_path, model_name)

    place_fake_model(tmp_path, model_name)

    assert is_model_present(tmp_path, model_name)


def test_another_model_in_the_folder_is_not_the_chosen_one(tmp_path: Path) -> None:
    place_fake_model(tmp_path, "large-v3")

    assert not is_model_present(tmp_path, "large-v3-turbo")


def test_a_snapshot_without_the_model_file_is_not_present(tmp_path: Path) -> None:
    place_fake_model(tmp_path)
    next(tmp_path.glob("models--*/snapshots/*/model.bin")).unlink()

    assert not is_model_present(tmp_path, "large-v3")
