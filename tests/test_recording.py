import queue

import pytest
from fakes import FakeClock, FakeDelivery, FakeListener, FakeMicrophone, Post

from assistant.core.events import CutOff, Error, RecordingLoudness, RecordingStarted, RecordingStopped
from assistant.core.messages import InboxMessage, KeyDown, LoudnessMeasured, MicFailed, MicOpened, SpeechSecond
from assistant.core.settings import Settings


def start_recording(post: Post, recording_number: int) -> None:
    post(KeyDown(), MicOpened(recording_number))


def test_key_pressed_while_idle_starts_recording(
    post: Post, fake_microphone: FakeMicrophone, fake_delivery: FakeDelivery
) -> None:
    post(KeyDown())

    assert fake_microphone.started == [1]
    assert fake_microphone.stopped == []
    assert fake_delivery.delivered == []


def test_recording_is_announced_as_started_only_when_the_microphone_opens(post: Post, listener: FakeListener) -> None:
    post(KeyDown())
    assert listener.take_events() == []

    post(MicOpened(1))

    assert listener.take_events() == [RecordingStarted()]


def test_key_pressed_while_recording_stops_it(
    post: Post, fake_microphone: FakeMicrophone, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    start_recording(post, 1)
    listener.take_events()

    post(KeyDown())

    assert fake_microphone.started == [1]
    assert fake_microphone.stopped == [1]
    assert fake_delivery.windows_read == [1]
    assert listener.take_events() == [RecordingStopped()]


def test_silence_for_the_silence_time_stops_recording(
    post: Post,
    fake_clock: FakeClock,
    fake_microphone: FakeMicrophone,
    fake_delivery: FakeDelivery,
    listener: FakeListener,
) -> None:
    start_recording(post, 1)
    listener.take_events()

    fake_clock.advance(15.0)
    post()

    assert fake_microphone.stopped == [1]
    assert fake_delivery.windows_read == [1]
    assert listener.take_events() == [RecordingStopped()]


def test_speech_pushes_the_silence_stop_back(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone
) -> None:
    start_recording(post, 1)

    fake_clock.advance(10.0)
    post(SpeechSecond(1))
    fake_clock.advance(10.0)
    post()
    assert fake_microphone.stopped == []

    fake_clock.advance(5.0)
    post()
    assert fake_microphone.stopped == [1]


def test_recording_reaching_the_cap_stops_and_is_cut_off(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone, listener: FakeListener
) -> None:
    start_recording(post, 1)
    listener.take_events()

    for _ in range(29):
        fake_clock.advance(10.0)
        post(SpeechSecond(1))
    assert fake_microphone.stopped == []

    fake_clock.advance(10.0)
    post()

    assert fake_microphone.stopped == [1]
    assert listener.take_events() == [RecordingStopped(), CutOff()]


def test_key_press_and_silence_together_stop_the_recording_once(
    post: Post,
    inbox: queue.Queue[InboxMessage],
    fake_clock: FakeClock,
    fake_microphone: FakeMicrophone,
    listener: FakeListener,
) -> None:
    start_recording(post, 1)
    listener.take_events()

    inbox.put(KeyDown())
    fake_clock.advance(15.0)
    post()

    assert fake_microphone.stopped == [1]
    assert listener.take_events() == [RecordingStopped()]


def test_speech_second_of_a_stopped_recording_is_ignored(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone
) -> None:
    start_recording(post, 1)
    post(KeyDown())
    start_recording(post, 2)

    fake_clock.advance(10.0)
    post(SpeechSecond(1))
    fake_clock.advance(5.0)
    post()

    assert fake_microphone.stopped == [1, 2]


def test_loudness_of_the_current_recording_is_announced(post: Post, listener: FakeListener) -> None:
    start_recording(post, 1)
    listener.take_events()

    post(LoudnessMeasured(1, 0.25))

    assert listener.take_events() == [RecordingLoudness(0.25)]


def test_loudness_after_the_stop_is_dropped(post: Post, listener: FakeListener) -> None:
    start_recording(post, 1)
    post(KeyDown())
    listener.take_events()

    post(LoudnessMeasured(1, 0.25))

    assert listener.take_events() == []


def test_loudness_of_an_old_recording_is_dropped(post: Post, listener: FakeListener) -> None:
    start_recording(post, 1)
    post(KeyDown())
    start_recording(post, 2)
    listener.take_events()

    post(LoudnessMeasured(1, 0.25))

    assert listener.take_events() == []


def test_microphone_failure_is_announced_and_goes_back_to_idle(
    post: Post, fake_microphone: FakeMicrophone, listener: FakeListener
) -> None:
    post(KeyDown())

    post(MicFailed(1, "no microphone found"))
    assert listener.take_events() == [Error("no microphone found")]

    post(KeyDown())
    assert fake_microphone.started == [1, 2]
    assert fake_microphone.stopped == []


def test_cap_of_a_stopped_recording_does_not_fire(
    post: Post,
    fake_clock: FakeClock,
    fake_microphone: FakeMicrophone,
    fake_delivery: FakeDelivery,
    listener: FakeListener,
) -> None:
    start_recording(post, 1)
    post(KeyDown())
    listener.take_events()

    fake_clock.advance(301.0)
    post()

    assert fake_microphone.stopped == [1]
    assert fake_delivery.windows_read == [1]
    assert listener.take_events() == []


@pytest.mark.parametrize(
    "settings",
    [pytest.param(Settings(silence_stop_seconds=3.0, recording_cap_seconds=10.0), id="short")],
)
def test_core_uses_the_times_from_the_settings(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone, listener: FakeListener
) -> None:
    start_recording(post, 1)
    fake_clock.advance(3.0)
    post()
    assert fake_microphone.stopped == [1]

    start_recording(post, 2)
    listener.take_events()
    for _ in range(4):
        fake_clock.advance(2.5)
        post(SpeechSecond(2))
    assert listener.take_events() == [RecordingStopped(), CutOff()]
    assert fake_microphone.stopped == [1, 2]
