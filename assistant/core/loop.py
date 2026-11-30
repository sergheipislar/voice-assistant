"""The core loop: the one thread that reads the inbox and owns all core state (AD-2)."""

import queue
from typing import assert_never

from assistant.core.events import EventAnnouncer
from assistant.core.gestures import Gestures
from assistant.core.messages import (
    Delivered,
    DeliveryFailed,
    FocusedWindow,
    InboxMessage,
    KeyDown,
    KeyUp,
    MicFailed,
    MicOpened,
    ModelLoaded,
    RecordingAudio,
    SpeechSecond,
    TextReady,
    TimerFired,
    TranscriptionFailed,
    WindowChanged,
)
from assistant.core.ports import Ports
from assistant.core.recording import Recording
from assistant.core.settings import Settings
from assistant.core.text_delivery import TextDelivery
from assistant.core.timers import Timers


class CoreLoop:
    def __init__(self, inbox: queue.Queue[InboxMessage], ports: Ports, settings: Settings) -> None:
        self._inbox = inbox
        self.timers = Timers(ports.clock)
        self.events = EventAnnouncer()
        self._text_delivery = TextDelivery(ports, self.events)
        self._recording = Recording(
            ports=ports, timers=self.timers, events=self.events, settings=settings, text_delivery=self._text_delivery
        )
        self._gestures = Gestures(ports, self.timers, self._recording, settings)

    def run_forever(self) -> None:
        while True:
            message = self._inbox.get()
            self._handle(message)

    def handle_waiting_messages(self) -> None:
        """Handle the messages already on the inbox, then return. Lets tests drive the loop without a thread."""
        while True:
            try:
                message = self._inbox.get_nowait()
            except queue.Empty:
                return
            self._handle(message)

    def _handle(self, message: InboxMessage) -> None:
        match message:
            case TimerFired():
                self.timers.handle(message)
            case KeyDown() | KeyUp():
                self._gestures.handle(message)
            case MicOpened() | SpeechSecond() | MicFailed():
                self._recording.handle(message)
            case RecordingAudio() | FocusedWindow() | ModelLoaded() | TextReady() | TranscriptionFailed():
                self._text_delivery.handle(message)
            case Delivered() | WindowChanged() | DeliveryFailed():
                self._text_delivery.handle_typing_result(message)
            case _:
                assert_never(message)
