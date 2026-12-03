"""Numbered recordings, toggled by the recording key (AD-4): starts and stops the microphone, owns the silence
and cap timers, and ignores microphone messages for any recording but the current one (AD-7, AD-8)."""

import logging

from assistant.core.events import CutOff, Error, EventAnnouncer, RecordingLoudness, RecordingStarted, RecordingStopped
from assistant.core.messages import LoudnessMeasured, MicFailed, MicOpened, SpeechSecond
from assistant.core.ports import Ports
from assistant.core.settings import Settings
from assistant.core.text_delivery import TextDelivery
from assistant.core.timers import Timers

logger = logging.getLogger(__name__)


class Recording:
    def __init__(
        self, *, ports: Ports, timers: Timers, events: EventAnnouncer, settings: Settings, text_delivery: TextDelivery
    ) -> None:
        self._clock = ports.clock
        self._microphone = ports.microphone
        self._delivery = ports.delivery
        self._timers = timers
        self._events = events
        self._settings = settings
        self._text_delivery = text_delivery
        self._recording_number = 0
        self._is_recording = False
        self._has_mic_opened = False

    def toggle(self) -> None:
        if self._is_recording:
            self.stop()
            return
        self.start()

    def start(self) -> None:
        self._recording_number += 1
        self._is_recording = True
        self._has_mic_opened = False
        self._microphone.start(self._recording_number)

    def stop(self) -> None:
        self._is_recording = False
        self._timers.cancel("silence")
        self._timers.cancel("cap")
        self._microphone.stop(self._recording_number)
        # Stopped before the microphone opened: there is no audio, and nothing was announced as started.
        if not self._has_mic_opened:
            return
        self._delivery.read_focused_window(self._recording_number)
        self._text_delivery.wait_in_line(self._recording_number)
        self._events.announce(RecordingStopped())

    def handle(self, message: MicOpened | SpeechSecond | LoudnessMeasured | MicFailed) -> None:
        if not self._is_recording or message.recording_number != self._recording_number:
            logger.debug("ignored %s for a recording that is not current", message)
            return
        match message:
            case MicOpened():
                self._mic_opened()
            case SpeechSecond():
                self._push_back_silence_stop()
            case LoudnessMeasured():
                self._events.announce(RecordingLoudness(message.loudness))
            case MicFailed():
                # Comes only instead of `MicOpened`, so no silence or cap timer is running yet: AD-8.
                logger.warning("microphone failed: %s", message.reason)
                self._is_recording = False
                self._events.announce(Error(message.reason))

    def _mic_opened(self) -> None:
        self._has_mic_opened = True
        self._events.announce(RecordingStarted())
        cap_at = self._clock.now() + self._settings.recording_cap_seconds
        self._timers.schedule("cap", cap_at, self._cut_off)
        self._push_back_silence_stop()

    def _push_back_silence_stop(self) -> None:
        silence_stop_at = self._clock.now() + self._settings.silence_stop_seconds
        self._timers.schedule("silence", silence_stop_at, self.stop)

    def _cut_off(self) -> None:
        self.stop()
        self._events.announce(CutOff())
