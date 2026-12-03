"""Times the pop-up fade: a final event starts the `popup` timer, any other event cancels it, and the firing
announces `PopupHide` (AD-3, AD-7)."""

from assistant.core.events import (
    EventAnnouncer,
    FinalEvent,
    OutgoingEvent,
    PopupHide,
    RecordingLoudness,
    RecordingStarted,
    RecordingStopped,
)
from assistant.core.ports import ClockPort
from assistant.core.timers import Timers


class PopupFade:
    def __init__(self, timers: Timers, clock: ClockPort, popup_seconds: float, events: EventAnnouncer) -> None:
        self._timers = timers
        self._clock = clock
        self._popup_seconds = popup_seconds
        self._events = events
        # Known from the events alone, so the fade never starts while bars are on: the spec's Overlap rule.
        self._is_recording = False

    def see(self, event: OutgoingEvent) -> None:
        match event:
            case RecordingStarted():
                self._is_recording = True
            case RecordingStopped():
                self._is_recording = False
        match event:
            case RecordingLoudness() | PopupHide():
                return
            case FinalEvent() if not self._is_recording:
                hide_at = self._clock.now() + self._popup_seconds
                self._timers.schedule("popup", hide_at, self._hide_popup)
            case _:
                self._timers.cancel("popup")

    def _hide_popup(self) -> None:
        self._events.announce(PopupHide())
