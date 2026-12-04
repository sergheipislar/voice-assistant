import pytest
from fakes import DeliverCall, FakeDelivery, FakeListener, FakeMicrophone, FakeRecognizer, Post, TranscribeCall

from assistant.core.events import (
    CopiedTypingFailed,
    CopiedWindowChanged,
    Error,
    ModelLoading,
    NothingHeard,
    RecordingStarted,
    RecordingStopped,
    TextTyped,
    Working,
)
from assistant.core.messages import (
    Delivered,
    DeliveryFailed,
    FocusedWindow,
    InboxMessage,
    KeyDown,
    MicFailed,
    MicOpened,
    ModelLoaded,
    RecordingAudio,
    TextReady,
    TranscriptionFailed,
    WindowChanged,
)

AUDIO = b"\x00\x00\x80\x3f"


def stop_recording(post: Post, recording_number: int) -> None:
    post(KeyDown(), MicOpened(recording_number), KeyDown())


def stop_recording_with_audio_and_window(post: Post, recording_number: int) -> None:
    stop_recording(post, recording_number)
    post(RecordingAudio(recording_number, AUDIO), FocusedWindow(recording_number, "editor"))


@pytest.mark.parametrize(
    "arrivals",
    [
        pytest.param([RecordingAudio(1, AUDIO), FocusedWindow(1, "editor")], id="audio-first"),
        pytest.param([FocusedWindow(1, "editor"), RecordingAudio(1, AUDIO)], id="window-first"),
    ],
)
def test_recording_goes_to_whisper_once_audio_and_window_are_in(
    post: Post, fake_recognizer: FakeRecognizer, listener: FakeListener, arrivals: list[InboxMessage]
) -> None:
    post(ModelLoaded())
    stop_recording(post, 1)
    listener.take_events()

    post(*arrivals)

    assert fake_recognizer.transcribed == [TranscribeCall(1, AUDIO, "en")]
    assert listener.take_events() == [Working()]


def test_next_recording_goes_to_whisper_only_after_the_previous_delivery_answered(
    post: Post, fake_recognizer: FakeRecognizer
) -> None:
    post(ModelLoaded())
    stop_recording(post, 1)
    stop_recording(post, 2)
    post(FocusedWindow(1, "editor"), FocusedWindow(2, "editor"), RecordingAudio(1, AUDIO), RecordingAudio(2, AUDIO))
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1]

    post(TextReady(1, "Hello."))
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1]

    post(Delivered(1))
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1, 2]


def test_recognized_text_is_typed_into_the_window_focused_at_stop(
    post: Post, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    post(ModelLoaded())
    stop_recording_with_audio_and_window(post, 1)
    listener.take_events()

    post(TextReady(1, "Hello."))
    assert fake_delivery.delivered == [DeliverCall(1, "editor", "Hello.")]

    post(Delivered(1))
    assert listener.take_events() == [TextTyped("Hello.")]


def test_empty_text_types_nothing(post: Post, fake_delivery: FakeDelivery, listener: FakeListener) -> None:
    post(ModelLoaded())
    stop_recording_with_audio_and_window(post, 1)
    listener.take_events()

    post(TextReady(1, ""))

    assert fake_delivery.delivered == []
    assert listener.take_events() == [NothingHeard()]


@pytest.mark.parametrize(
    ("typing_result", "announced"),
    [
        pytest.param(WindowChanged(1), CopiedWindowChanged("Hello."), id="window-changed"),
        pytest.param(DeliveryFailed(1, "xdotool exited with 1"), CopiedTypingFailed("Hello."), id="typing-failed"),
    ],
)
def test_text_that_could_not_be_typed_is_copied(
    post: Post,
    fake_delivery: FakeDelivery,
    listener: FakeListener,
    typing_result: InboxMessage,
    announced: CopiedWindowChanged | CopiedTypingFailed,
) -> None:
    post(ModelLoaded())
    stop_recording_with_audio_and_window(post, 1)
    post(TextReady(1, "Hello."))
    listener.take_events()

    post(typing_result)

    assert fake_delivery.copied == ["Hello."]
    assert listener.take_events() == [announced]


def test_whisper_failure_is_announced_and_the_next_recording_goes_on(
    post: Post, fake_recognizer: FakeRecognizer, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    post(ModelLoaded())
    stop_recording_with_audio_and_window(post, 1)
    stop_recording_with_audio_and_window(post, 2)
    listener.take_events()

    post(TranscriptionFailed(1, "out of memory"))
    assert listener.take_events() == [Error("out of memory"), Working()]
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1, 2]

    post(TextReady(2, "Hello."))
    assert fake_delivery.delivered == [DeliverCall(1, "editor", "Hello.")]


def test_recordings_wait_in_order_while_the_model_loads(
    post: Post, fake_recognizer: FakeRecognizer, listener: FakeListener
) -> None:
    stop_recording_with_audio_and_window(post, 1)
    stop_recording_with_audio_and_window(post, 2)
    assert listener.take_events() == [
        RecordingStarted(),
        RecordingStopped(),
        ModelLoading(),
        RecordingStarted(),
        RecordingStopped(),
        ModelLoading(),
    ]
    assert fake_recognizer.transcribed == []

    post(ModelLoaded())
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1]

    post(TextReady(1, "Hello."), Delivered(1))
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1, 2]


@pytest.mark.parametrize(
    "late_answer",
    [
        pytest.param(MicOpened(1), id="late-mic-opened"),
        pytest.param(MicFailed(1, "no microphone found"), id="late-mic-failed"),
    ],
)
def test_recording_stopped_before_the_microphone_opened_is_dropped(
    post: Post,
    fake_microphone: FakeMicrophone,
    fake_recognizer: FakeRecognizer,
    fake_delivery: FakeDelivery,
    listener: FakeListener,
    late_answer: InboxMessage,
) -> None:
    post(ModelLoaded(), KeyDown(), KeyDown())
    assert fake_microphone.stopped == [1]
    assert fake_delivery.windows_read == []
    assert listener.take_events() == []

    post(late_answer, RecordingAudio(1, AUDIO))
    assert listener.take_events() == []
    stop_recording_with_audio_and_window(post, 2)

    assert [call.recording_number for call in fake_recognizer.transcribed] == [2]


def test_each_recording_is_typed_into_its_own_window(post: Post, fake_delivery: FakeDelivery) -> None:
    post(ModelLoaded())
    stop_recording(post, 1)
    stop_recording(post, 2)
    post(FocusedWindow(1, "editor"), FocusedWindow(2, "terminal"), RecordingAudio(1, AUDIO), RecordingAudio(2, AUDIO))

    post(TextReady(1, "Hello."), Delivered(1), TextReady(2, "ls"))

    assert fake_delivery.delivered == [DeliverCall(1, "editor", "Hello."), DeliverCall(2, "terminal", "ls")]


def test_job_after_a_copied_text_reports_its_own_text(
    post: Post, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    post(ModelLoaded())
    stop_recording_with_audio_and_window(post, 1)
    stop_recording_with_audio_and_window(post, 2)
    post(TextReady(1, "Hello."), WindowChanged(1), TextReady(2, "World."))
    listener.take_events()

    post(Delivered(2))

    assert fake_delivery.copied == ["Hello."]
    assert listener.take_events() == [TextTyped("World.")]
