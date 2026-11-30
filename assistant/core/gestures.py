"""The Space and Pause gestures (AD-4): a Space hold starts recording, a Space tap stops it or types a space,
and Pause toggles."""

from assistant.core.messages import KeyDown, KeyUp
from assistant.core.ports import Ports
from assistant.core.recording import Recording
from assistant.core.settings import Settings
from assistant.core.timers import Timers


class Gestures:
    def __init__(self, ports: Ports, timers: Timers, recording: Recording, settings: Settings) -> None:
        self._clock = ports.clock
        self._delivery = ports.delivery
        self._timers = timers
        self._recording = recording
        self._hold_seconds = settings.hold_seconds
        # Space is down and has done nothing yet: its release types a space unless the hold is reached first.
        self._is_space_press_pending = False

    def handle(self, message: KeyDown | KeyUp) -> None:
        match message:
            case KeyDown(key="space"):
                self._space_down()
            case KeyUp(key="space"):
                self._space_up()
            case KeyDown(key="pause"):
                self._pause_down()

    def _space_down(self) -> None:
        # Stopping on the press, not the release, makes the stop feel instant.
        if self._recording.is_recording:
            self._recording.stop()
            return
        self._is_space_press_pending = True
        hold_reached_at = self._clock.now() + self._hold_seconds
        self._timers.schedule("hold", hold_reached_at, self._hold_reached)

    def _hold_reached(self) -> None:
        self._is_space_press_pending = False
        self._recording.start()

    def _space_up(self) -> None:
        if not self._is_space_press_pending:
            return
        self._drop_space_press()
        self._delivery.type_space()

    def _pause_down(self) -> None:
        if self._is_space_press_pending:
            self._drop_space_press()
        if self._recording.is_recording:
            self._recording.stop()
        else:
            self._recording.start()

    def _drop_space_press(self) -> None:
        self._is_space_press_pending = False
        self._timers.cancel("hold")
