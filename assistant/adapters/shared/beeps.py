"""Beeps that tell by ear when a recording starts and stops: a listener on its own thread (AD-3, CAP-9)."""

import queue

import numpy as np
import sounddevice as sd

from assistant.core.events import OutgoingEvent, RecordingStarted, RecordingStopped

SAMPLE_RATE = 16000
BEEP_SECONDS = 0.15
VOLUME = 0.2


def make_tone(frequency_hz: float) -> np.ndarray[tuple[int], np.dtype[np.float32]]:
    times = np.arange(int(SAMPLE_RATE * BEEP_SECONDS)) / SAMPLE_RATE
    return (VOLUME * np.sin(2 * np.pi * frequency_hz * times)).astype(np.float32)


START_BEEP = make_tone(880)
STOP_BEEP = make_tone(440)


def beep_for(event: OutgoingEvent) -> None:
    match event:
        case RecordingStarted():
            sd.play(START_BEEP, SAMPLE_RATE)
        case RecordingStopped():
            sd.play(STOP_BEEP, SAMPLE_RATE)


def run_forever(events_queue: queue.Queue[OutgoingEvent]) -> None:
    while True:
        event = events_queue.get()
        beep_for(event)
