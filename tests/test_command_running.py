import pytest
from fakes import DeliverCall, EnterCall, EraseCall, FakeDelivery, FakeListener, FakeRecognizer, Post
from test_text_delivery import AUDIO, stop_recording

from assistant.core.command_phrases import ENGLISH
from assistant.core.events import (
    LanguageChanged,
    SendRefused,
    Sent,
    TextTyped,
    UndoDone,
    UndoRefused,
)
from assistant.core.messages import (
    Delivered,
    DeliveryFailed,
    FocusedWindow,
    InboxMessage,
    ModelLoaded,
    RecordingAudio,
    TextReady,
    WindowChanged,
)
from assistant.core.settings import Commands, Settings


def dictate(post: Post, recording_number: int, text: str, window: object = "editor") -> None:
    """One recording from the key press to Whisper's text, with `window` focused when it stopped."""
    stop_recording(post, recording_number)
    post(RecordingAudio(recording_number, AUDIO), FocusedWindow(recording_number, window))
    post(TextReady(recording_number, text))


@pytest.fixture
def loaded(post: Post) -> Post:
    post(ModelLoaded())
    return post


def test_send_presses_enter_in_the_window_of_its_recording(
    loaded: Post, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    dictate(loaded, 1, "Hello there.", window="editor")
    loaded(Delivered(1))
    dictate(loaded, 2, "Assistant, send.", window="terminal")
    assert fake_delivery.enters == [EnterCall(2, "terminal")]
    listener.take_events()

    loaded(Delivered(2))

    assert listener.take_events() == [Sent()]


def test_send_with_nothing_typed_still_presses_enter(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Assistant, send.")

    assert fake_delivery.enters == [EnterCall(1, "editor")]


def test_send_into_a_changed_window_is_refused(loaded: Post, listener: FakeListener) -> None:
    dictate(loaded, 1, "Assistant, send.")
    listener.take_events()

    loaded(WindowChanged(1))

    assert listener.take_events() == [SendRefused("window changed")]


def test_undo_erases_the_last_typed_text_in_its_window(
    loaded: Post, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    dictate(loaded, 1, "Hello there.", window="editor")
    loaded(Delivered(1))
    dictate(loaded, 2, "Assistant undo that", window="editor")
    assert fake_delivery.erased == [EraseCall(2, "editor", 12)]
    listener.take_events()

    loaded(Delivered(2))

    assert listener.take_events() == [UndoDone()]


def test_undo_counts_code_points_after_nfc(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Bună ă")
    loaded(Delivered(1))

    dictate(loaded, 2, "Assistant, undo.")

    assert fake_delivery.erased == [EraseCall(2, "editor", 6)]


def test_undo_into_a_changed_window_is_refused_and_can_be_tried_again(
    loaded: Post, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    dictate(loaded, 1, "Hello there.")
    loaded(Delivered(1))
    dictate(loaded, 2, "Assistant, undo.")
    listener.take_events()

    loaded(WindowChanged(2))
    assert listener.take_events() == [UndoRefused("window changed")]

    dictate(loaded, 3, "Assistant, undo.")
    assert fake_delivery.erased == [EraseCall(2, "editor", 12), EraseCall(3, "editor", 12)]


def test_undo_after_send_is_refused(loaded: Post, fake_delivery: FakeDelivery, listener: FakeListener) -> None:
    dictate(loaded, 1, "Hello there.")
    loaded(Delivered(1))
    dictate(loaded, 2, "Assistant, send.")
    loaded(Delivered(2))
    listener.take_events()

    dictate(loaded, 3, "Assistant, undo that.")

    assert fake_delivery.erased == []
    assert UndoRefused("already sent") in listener.take_events()


@pytest.mark.parametrize(
    "earlier_dictations",
    [
        pytest.param([], id="nothing-typed"),
        pytest.param([("Hello.", Delivered(1)), ("Assistant, undo.", Delivered(2))], id="twice"),
        pytest.param([("Hello.", WindowChanged(1))], id="after-a-copy"),
        pytest.param([("Hello.", DeliveryFailed(1, "xdotool exited with code 1"))], id="after-typing-failed"),
        pytest.param(
            [("Hello.", Delivered(1)), ("Assistant, send.", Delivered(2)), ("World.", WindowChanged(3))],
            id="copy-after-send",
        ),
        pytest.param([("Assistant, send.", Delivered(1))], id="send-with-nothing-typed"),
    ],
)
def test_undo_with_nothing_to_undo_is_refused(
    loaded: Post,
    fake_delivery: FakeDelivery,
    listener: FakeListener,
    earlier_dictations: list[tuple[str, InboxMessage]],
) -> None:
    for recording_number, (text, delivery_answer) in enumerate(earlier_dictations, start=1):
        dictate(loaded, recording_number, text)
        loaded(delivery_answer)
    erased_before = list(fake_delivery.erased)
    listener.take_events()

    dictate(loaded, len(earlier_dictations) + 1, "Assistant, undo.")

    assert fake_delivery.erased == erased_before
    assert UndoRefused("nothing to undo") in listener.take_events()


def test_switch_language_applies_to_the_next_recording(
    loaded: Post, fake_recognizer: FakeRecognizer, listener: FakeListener
) -> None:
    dictate(loaded, 1, "Assistant, switch language to Romanian.")
    assert listener.take_events()[-1] == LanguageChanged("ro")

    dictate(loaded, 2, "Bună ziua.")

    assert [call.language for call in fake_recognizer.transcribed] == ["en", "ro"]


def test_undo_after_a_send_refused_for_a_changed_window_still_erases(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Hello there.")
    loaded(Delivered(1))
    dictate(loaded, 2, "Assistant, send.")
    loaded(WindowChanged(2))

    dictate(loaded, 3, "Assistant, undo.")

    assert fake_delivery.erased == [EraseCall(3, "editor", 12)]


def test_a_new_typed_text_replaces_the_undo_record(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Hello.")
    loaded(Delivered(1))
    dictate(loaded, 2, "World again.")
    loaded(Delivered(2))

    dictate(loaded, 3, "Assistant, undo.")

    assert fake_delivery.erased == [EraseCall(3, "editor", 12)]


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param(
            Settings(commands=Commands(en=ENGLISH.model_copy(update={"send": ("submit",)}))),
            id="english-send-is-submit",
        )
    ],
)
def test_command_phrases_come_from_the_settings(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Assistant, submit.")

    assert fake_delivery.enters == [EnterCall(1, "editor")]


def test_command_in_romanian_is_run_after_switching_to_romanian(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Assistant, switch language to Romanian.")

    dictate(loaded, 2, "Asistent, trimite.")

    assert fake_delivery.enters == [EnterCall(1, "editor")]


def test_switching_back_to_english_from_russian(loaded: Post, fake_recognizer: FakeRecognizer) -> None:
    dictate(loaded, 1, "Assistant, switch language to Russian.")
    dictate(loaded, 2, "Ассистент, смени язык на английский.")

    dictate(loaded, 3, "Hello.")

    assert [call.language for call in fake_recognizer.transcribed] == ["en", "ru", "en"]


def test_command_in_russian_is_run_after_switching_to_russian(loaded: Post, fake_delivery: FakeDelivery) -> None:
    dictate(loaded, 1, "Assistant, switch language to Russian.")

    dictate(loaded, 2, "Ассистент, отправь.")

    assert fake_delivery.enters == [EnterCall(1, "editor")]


@pytest.mark.parametrize("text", ["Assistant, open the browser.", "Send it now."], ids=["unknown-command", "no-name"])
def test_text_that_is_not_a_command_is_typed_as_heard(loaded: Post, fake_delivery: FakeDelivery, text: str) -> None:
    dictate(loaded, 1, text)

    assert fake_delivery.delivered == [DeliverCall(1, "editor", text)]
    assert fake_delivery.enters == []
    assert fake_delivery.erased == []


def test_undo_waits_for_the_typing_before_it_and_erases_all_of_it(
    loaded: Post, fake_recognizer: FakeRecognizer, fake_delivery: FakeDelivery, listener: FakeListener
) -> None:
    long_text = "word " * 40 + "end."
    dictate(loaded, 1, long_text)
    stop_recording(loaded, 2)
    loaded(RecordingAudio(2, AUDIO), FocusedWindow(2, "editor"))
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1]

    loaded(Delivered(1))
    assert [call.recording_number for call in fake_recognizer.transcribed] == [1, 2]
    loaded(TextReady(2, "Assistant, undo that."))

    assert fake_delivery.erased == [EraseCall(2, "editor", len(long_text))]
    assert TextTyped(long_text) in listener.take_events()


@pytest.mark.parametrize(
    ("command_text", "refusal"),
    [
        pytest.param("Assistant, undo.", UndoRefused("typing failed"), id="backspace"),
        pytest.param("Assistant, send.", SendRefused("typing failed"), id="enter"),
    ],
)
def test_failed_backspace_or_enter_is_refused_and_clears_the_undo_record(
    loaded: Post, listener: FakeListener, command_text: str, refusal: UndoRefused | SendRefused
) -> None:
    dictate(loaded, 1, "Hello there.")
    loaded(Delivered(1))
    dictate(loaded, 2, command_text)
    listener.take_events()

    loaded(DeliveryFailed(2, "xdotool exited with code 1"))
    assert listener.take_events()[0] == refusal

    dictate(loaded, 3, "Assistant, undo.")
    assert UndoRefused("nothing to undo") in listener.take_events()
