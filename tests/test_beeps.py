"""The beeps listener with `sounddevice` playback replaced by a fake."""

import numpy as np
import pytest
import sounddevice as sd

from assistant.adapters.shared.beeps import START_BEEP, STOP_BEEP, beep_for
from assistant.core.events import RecordingStarted, RecordingStopped, Working


def test_a_start_beep_on_start_a_different_stop_beep_on_stop_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    played_beeps: list[np.ndarray] = []
    monkeypatch.setattr(sd, "play", lambda tone, sample_rate: played_beeps.append(tone))

    for event in [RecordingStarted(), Working(), RecordingStopped()]:
        beep_for(event)

    [first_beep, second_beep] = played_beeps
    assert first_beep is START_BEEP
    assert second_beep is STOP_BEEP
    assert not np.array_equal(START_BEEP, STOP_BEEP)
