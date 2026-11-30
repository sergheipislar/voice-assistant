from fakes import FakeClock, FakeDelivery, FakeListener, FakeMicrophone, Post

from assistant.core.events import RecordingStarted, RecordingStopped
from assistant.core.messages import KeyDown, KeyUp, MicOpened


def test_space_held_for_the_hold_time_starts_recording_and_its_release_does_nothing(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone, fake_delivery: FakeDelivery
) -> None:
    post(KeyDown("space"))
    fake_clock.advance(0.5)
    post(KeyUp("space"))

    assert fake_microphone.started == [1]
    assert fake_microphone.stopped == []
    assert fake_delivery.spaces_typed == 0


def test_recording_is_announced_as_started_only_when_the_microphone_opens(
    post: Post, fake_clock: FakeClock, listener: FakeListener
) -> None:
    post(KeyDown("space"))
    fake_clock.advance(0.5)
    post()
    assert listener.take_events() == []

    post(MicOpened(1))

    assert listener.take_events() == [RecordingStarted()]


def test_space_tapped_while_idle_types_a_space(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone, fake_delivery: FakeDelivery
) -> None:
    post(KeyDown("space"))
    fake_clock.advance(0.4)
    post(KeyUp("space"))
    fake_clock.advance(1.0)
    post()

    assert fake_delivery.spaces_typed == 1
    assert fake_microphone.started == []


def test_space_pressed_while_recording_stops_it_and_its_release_does_nothing(
    post: Post, fake_microphone: FakeMicrophone, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    post(KeyDown("pause"), KeyUp("pause"), MicOpened(1))
    listener.take_events()

    post(KeyDown("space"))
    assert fake_microphone.stopped == [1]
    assert fake_delivery.windows_read == [1]
    assert listener.take_events() == [RecordingStopped()]

    post(KeyUp("space"))
    assert fake_delivery.spaces_typed == 0
    assert fake_microphone.started == [1]


def test_pause_pressed_while_idle_starts_recording_at_once(post: Post, fake_microphone: FakeMicrophone) -> None:
    post(KeyDown("pause"), KeyUp("pause"))

    assert fake_microphone.started == [1]
    assert fake_microphone.stopped == []


def test_pause_pressed_while_recording_stops_it(post: Post, fake_microphone: FakeMicrophone) -> None:
    post(KeyDown("pause"), KeyUp("pause"), MicOpened(1))

    post(KeyDown("pause"), KeyUp("pause"))

    assert fake_microphone.started == [1]
    assert fake_microphone.stopped == [1]


def test_pause_during_a_space_hold_starts_recording_and_the_space_types_nothing(
    post: Post, fake_clock: FakeClock, fake_microphone: FakeMicrophone, fake_delivery: FakeDelivery
) -> None:
    post(KeyDown("space"), KeyDown("pause"))
    fake_clock.advance(1.0)
    post(KeyUp("pause"), KeyUp("space"))

    assert fake_microphone.started == [1]
    assert fake_microphone.stopped == []
    assert fake_delivery.spaces_typed == 0
