import pytest

from assistant.adapters.shared.popup import bar_heights, popup_text
from assistant.core.events import (
    CopiedTypingFailed,
    CopiedWindowChanged,
    Error,
    ModelLoading,
    NothingHeard,
    OutgoingEvent,
    PopupHide,
    RecordingLoudness,
    RecordingStarted,
    RecordingStopped,
    TextTyped,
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
        pytest.param(RecordingStarted(), None, id="recording-started-shows-bars"),
        pytest.param(RecordingLoudness(0.5), None, id="loudness-moves-bars"),
        pytest.param(PopupHide(), None, id="hide"),
    ],
)
def test_popup_text(event: OutgoingEvent, line: str | None) -> None:
    assert popup_text(event) == line


def test_text_over_200_characters_is_cut() -> None:
    assert popup_text(TextTyped("a" * 600)) == "a" * 200 + "…"


def test_bar_heights_follow_decibels_from_minus_60_to_minus_20() -> None:
    heights = bar_heights([0.0, 0.0001, 0.001, 0.01, 0.1, 1.0])

    assert heights == pytest.approx([0.0, 0.0, 0.0, 0.5, 1.0, 1.0])
