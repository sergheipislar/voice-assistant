"""The microphone adapter with a fake `sounddevice` stream; silence goes through the real Silero detector."""

import queue
import threading
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
import sounddevice as sd

from assistant.adapters.shared import microphone
from assistant.adapters.shared.microphone import BLOCK_SAMPLES, SAMPLE_RATE, Microphone
from assistant.core.messages import (
    InboxMessage,
    LoudnessMeasured,
    MicFailed,
    MicOpened,
    RecordingAudio,
    SpeechSecond,
)

SECONDS_TO_WAIT = 10.0
type BlockCallback = Callable[[np.ndarray[Any, Any], int, Any, Any], None]


class FakeInputStream:
    """Keeps the callback, so a test can hand it blocks as PortAudio would."""

    def __init__(self, callback: BlockCallback) -> None:
        self.callback = callback
        self.is_started = False
        self.is_closed = False

    def start(self) -> None:
        self.is_started = True

    def close(self) -> None:
        self.is_closed = True

    def record(self, samples: np.ndarray[Any, Any]) -> None:
        for block_start in range(0, len(samples), BLOCK_SAMPLES):
            block = samples[block_start : block_start + BLOCK_SAMPLES].reshape(-1, 1)
            self.callback(block, BLOCK_SAMPLES, None, None)


class UnopenableInputStream:
    def __init__(self, **stream_options: Any) -> None:
        raise sd.PortAudioError("Error querying device -1")


def open_fake_streams(monkeypatch: pytest.MonkeyPatch) -> list[FakeInputStream]:
    opened_streams: list[FakeInputStream] = []

    def open_fake_stream(**stream_options: Any) -> FakeInputStream:
        assert stream_options["samplerate"] == SAMPLE_RATE
        assert stream_options["channels"] == 1
        assert stream_options["dtype"] == "float32"
        opened_streams.append(FakeInputStream(stream_options["callback"]))
        return opened_streams[-1]

    monkeypatch.setattr(sd, "InputStream", open_fake_stream)
    return opened_streams


@pytest.fixture
def opened_streams(monkeypatch: pytest.MonkeyPatch) -> list[FakeInputStream]:
    return open_fake_streams(monkeypatch)


@pytest.fixture
def running_microphone(inbox: queue.Queue[InboxMessage], opened_streams: list[FakeInputStream]) -> Microphone:
    the_microphone = Microphone(inbox)
    microphone_thread = threading.Thread(target=the_microphone.run_forever, name="microphone", daemon=True)
    microphone_thread.start()
    return the_microphone


def take_messages_until_audio(inbox: queue.Queue[InboxMessage]) -> list[InboxMessage]:
    messages = [inbox.get(timeout=SECONDS_TO_WAIT)]
    while not isinstance(messages[-1], RecordingAudio):
        messages.append(inbox.get(timeout=SECONDS_TO_WAIT))
    return messages


def without_loudness(messages: list[InboxMessage]) -> list[InboxMessage]:
    return [message for message in messages if not isinstance(message, LoudnessMeasured)]


def silence(seconds: float) -> np.ndarray[Any, Any]:
    return np.zeros(round(seconds * SAMPLE_RATE), dtype=np.float32)


def record_blocks(
    running_microphone: Microphone,
    inbox: queue.Queue[InboxMessage],
    opened_streams: list[FakeInputStream],
    samples: np.ndarray[Any, Any],
) -> list[InboxMessage]:
    running_microphone.start(1)
    opened_message = inbox.get(timeout=SECONDS_TO_WAIT)
    opened_streams[-1].record(samples)
    running_microphone.stop(1)
    return [opened_message, *take_messages_until_audio(inbox)]


def test_speech_gives_a_speech_second_for_each_full_second_the_detector_calls_speech(
    running_microphone: Microphone,
    inbox: queue.Queue[InboxMessage],
    opened_streams: list[FakeInputStream],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked_seconds: list[np.ndarray[Any, Any]] = []

    def fake_detector(samples: np.ndarray[Any, Any], options: object) -> list[dict[str, int]]:
        # Stands in for Silero: a second with any non-zero sample is speech.
        checked_seconds.append(samples)
        return [{"start": 0, "end": SAMPLE_RATE}] if samples.any() else []

    monkeypatch.setattr(microphone, "get_speech_timestamps", fake_detector)
    one_second_of_speech = np.full(SAMPLE_RATE, 0.5, dtype=np.float32)
    samples = np.concatenate([one_second_of_speech, silence(2)])

    messages = record_blocks(running_microphone, inbox, opened_streams, samples)

    assert without_loudness(messages) == [MicOpened(1), SpeechSecond(1), RecordingAudio(1, samples.tobytes())]
    assert [len(second) for second in checked_seconds] == [SAMPLE_RATE, SAMPLE_RATE, SAMPLE_RATE]


def test_silence_gives_no_speech_second(
    running_microphone: Microphone, inbox: queue.Queue[InboxMessage], opened_streams: list[FakeInputStream]
) -> None:
    messages = record_blocks(running_microphone, inbox, opened_streams, silence(3))

    assert without_loudness(messages) == [MicOpened(1), RecordingAudio(1, silence(3).tobytes())]


def test_each_block_gives_its_loudness_as_the_root_mean_square(
    running_microphone: Microphone, inbox: queue.Queue[InboxMessage], opened_streams: list[FakeInputStream]
) -> None:
    loud_block = np.tile(np.array([0.5, -0.5], dtype=np.float32), BLOCK_SAMPLES // 2)
    samples = np.concatenate([silence(0.1), loud_block])

    messages = record_blocks(running_microphone, inbox, opened_streams, samples)

    loudnesses = [message for message in messages if isinstance(message, LoudnessMeasured)]
    assert loudnesses == [LoudnessMeasured(1, 0.0), LoudnessMeasured(1, 0.5)]


def test_the_stream_is_started_before_mic_opened_and_closed_before_the_audio(
    running_microphone: Microphone, inbox: queue.Queue[InboxMessage], opened_streams: list[FakeInputStream]
) -> None:
    running_microphone.start(1)
    assert inbox.get(timeout=SECONDS_TO_WAIT) == MicOpened(1)
    [stream] = opened_streams
    assert stream.is_started
    assert not stream.is_closed

    running_microphone.stop(1)

    assert isinstance(inbox.get(timeout=SECONDS_TO_WAIT), RecordingAudio)
    assert stream.is_closed


def test_a_microphone_that_wont_open_fails_and_the_next_recording_still_opens(
    running_microphone: Microphone, inbox: queue.Queue[InboxMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sd, "InputStream", UnopenableInputStream)
    running_microphone.start(1)
    assert inbox.get(timeout=SECONDS_TO_WAIT) == MicFailed(1, "Error querying device -1")

    open_fake_streams(monkeypatch)
    running_microphone.start(2)

    assert inbox.get(timeout=SECONDS_TO_WAIT) == MicOpened(2)
