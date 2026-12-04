import pytest
from fakes import FakeClock, FakeListener, Post

from assistant.core.events import Error, FinalEvent, PopupHide, RecordingStarted, RecordingStopped, TextTyped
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
from assistant.core.settings import Settings

AUDIO = b"\x00\x00\x80\x3f"
STOPPED_WITH_AUDIO_AND_WINDOW: list[InboxMessage] = [
    ModelLoaded(),
    KeyDown(),
    MicOpened(1),
    KeyDown(),
    RecordingAudio(1, AUDIO),
    FocusedWindow(1, "editor"),
]


@pytest.mark.parametrize(
    "arrivals",
    [
        pytest.param([*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "Hello."), Delivered(1)], id="text-typed"),
        pytest.param([*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "")], id="nothing-heard"),
        pytest.param([*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "Hello."), WindowChanged(1)], id="window-changed"),
        pytest.param(
            [*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "Hello."), DeliveryFailed(1, "xdotool exited with code 1")],
            id="typing-failed",
        ),
        pytest.param([*STOPPED_WITH_AUDIO_AND_WINDOW, TranscriptionFailed(1, "out of memory")], id="whisper-failed"),
        pytest.param([*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "Assistant, send."), Delivered(1)], id="sent"),
        pytest.param(
            [*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "Assistant, switch language to Romanian.")],
            id="language-changed",
        ),
        pytest.param([KeyDown(), MicFailed(1, "no microphone found")], id="microphone-failed"),
    ],
)
def test_pop_up_hides_popup_seconds_after_a_final_message(
    post: Post, fake_clock: FakeClock, listener: FakeListener, arrivals: list[InboxMessage]
) -> None:
    post(*arrivals)
    assert isinstance(listener.take_events()[-1], FinalEvent)

    fake_clock.advance(4.9)
    post()
    assert listener.take_events() == []

    fake_clock.advance(0.1)
    post()
    assert listener.take_events() == [PopupHide()]


def test_steps_before_the_final_message_stay_until_replaced(
    post: Post, fake_clock: FakeClock, listener: FakeListener
) -> None:
    post(KeyDown(), MicOpened(1), KeyDown())
    post(RecordingAudio(1, AUDIO), FocusedWindow(1, "editor"))
    listener.take_events()

    fake_clock.advance(60.0)
    post()

    assert listener.take_events() == []


def test_new_recording_during_the_fade_cancels_it(post: Post, fake_clock: FakeClock, listener: FakeListener) -> None:
    post(*STOPPED_WITH_AUDIO_AND_WINDOW, TextReady(1, "Hello."), Delivered(1))
    fake_clock.advance(3.0)
    post(KeyDown(), MicOpened(2))
    listener.take_events()

    fake_clock.advance(10.0)
    post()

    assert listener.take_events() == []


def test_final_message_of_an_earlier_recording_during_a_recording_starts_no_fade(
    post: Post, fake_clock: FakeClock, listener: FakeListener
) -> None:
    post(*STOPPED_WITH_AUDIO_AND_WINDOW, KeyDown(), MicOpened(2))
    post(TextReady(1, "Hello."), Delivered(1))
    assert listener.take_events()[-1] == TextTyped("Hello.")

    fake_clock.advance(10.0)
    post()

    assert listener.take_events() == []


def test_first_final_message_after_the_stop_starts_the_fade(
    post: Post, fake_clock: FakeClock, listener: FakeListener
) -> None:
    post(*STOPPED_WITH_AUDIO_AND_WINDOW, KeyDown(), MicOpened(2))
    post(TextReady(1, "Hello."), Delivered(1))
    post(KeyDown(), RecordingAudio(2, AUDIO), FocusedWindow(2, "editor"), TextReady(2, "Again."), Delivered(2))
    assert listener.take_events()[-1] == TextTyped("Again.")

    fake_clock.advance(5.0)
    post()

    assert listener.take_events() == [PopupHide()]


@pytest.mark.parametrize("settings", [pytest.param(Settings(popup_seconds=2.0), id="two-seconds")])
def test_fade_uses_popup_seconds_from_the_settings(post: Post, fake_clock: FakeClock, listener: FakeListener) -> None:
    post(KeyDown(), MicFailed(1, "no microphone found"))
    listener.take_events()

    fake_clock.advance(2.0)
    post()

    assert listener.take_events() == [PopupHide()]


def test_recording_start_after_a_hide_announces_no_second_hide(
    post: Post, fake_clock: FakeClock, listener: FakeListener
) -> None:
    post(KeyDown(), MicFailed(1, "no microphone found"))
    fake_clock.advance(5.0)
    post(KeyDown(), MicOpened(2), KeyDown())

    assert listener.take_events() == [Error("no microphone found"), PopupHide(), RecordingStarted(), RecordingStopped()]
