import pytest

from assistant.adapters.shared.popup import bar_heights, popup_text
from assistant.core.command_phrases import Language
from assistant.core.events import (
    CopiedTypingFailed,
    CopiedWindowChanged,
    Error,
    LanguageChanged,
    ModelLoading,
    NothingHeard,
    OutgoingEvent,
    PopupHide,
    RecordingLoudness,
    RecordingStarted,
    RecordingStopped,
    SendRefused,
    Sent,
    TextTyped,
    UndoDone,
    UndoRefused,
    Working,
)


@pytest.mark.parametrize(
    ("event", "line"),
    [
        pytest.param(RecordingStopped(), "Stopped", id="stopped"),
        pytest.param(ModelLoading(), "Model loading…", id="model-loading"),
        pytest.param(Working(), "Working…", id="working"),
        pytest.param(TextTyped("Hello, world."), "Hello, world.", id="text-typed"),
        pytest.param(NothingHeard(), "Nothing heard", id="nothing-heard"),
        pytest.param(CopiedWindowChanged("Hello."), "Window changed, text copied", id="window-changed"),
        pytest.param(CopiedTypingFailed("Hello."), "Typing failed, text copied", id="typing-failed"),
        pytest.param(Error("no microphone found"), "Error: no microphone found", id="error"),
        pytest.param(Sent(), "Sent", id="sent"),
        pytest.param(UndoDone(), "Undone", id="undone"),
        pytest.param(UndoRefused("already sent"), "Can't undo: already sent", id="undo-refused"),
        pytest.param(SendRefused("window changed"), "Not sent: window changed", id="send-refused"),
        pytest.param(RecordingStarted(), None, id="recording-started-shows-bars"),
        pytest.param(RecordingLoudness(0.5), None, id="loudness-moves-bars"),
        pytest.param(PopupHide(), None, id="hide"),
    ],
)
def test_popup_text(event: OutgoingEvent, line: str | None) -> None:
    assert popup_text(event) == line


@pytest.mark.parametrize(
    ("language", "line"),
    [
        pytest.param("en", "Language: English", id="en"),
        pytest.param("ro", "Language: Romanian", id="ro"),
        pytest.param("es", "Language: Spanish", id="es"),
        pytest.param("bg", "Language: Bulgarian", id="bg"),
        pytest.param("ru", "Language: Russian", id="ru"),
        pytest.param("uk", "Language: Ukrainian", id="uk"),
    ],
)
def test_language_changed_names_the_language_in_english(language: Language, line: str) -> None:
    assert popup_text(LanguageChanged(language)) == line


def test_text_over_200_characters_is_cut() -> None:
    assert popup_text(TextTyped("a" * 600)) == "a" * 200 + "…"


def test_bar_heights_follow_decibels_from_minus_60_to_minus_20() -> None:
    heights = bar_heights([0.0, 0.0001, 0.001, 0.01, 0.1, 1.0])

    assert heights == pytest.approx([0.0, 0.0, 0.0, 0.5, 1.0, 1.0])
