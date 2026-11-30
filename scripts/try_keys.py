"""Try the Ubuntu keys by hand: the real clock, core loop and keys, with stand-ins for the rest. Deleted in story 5."""

import queue
import threading

from assistant.adapters.shared.clock import RealClock
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.core.events import OutgoingEvent
from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage, MicOpened, RecordingAudio
from assistant.core.ports import Ports
from assistant.core.settings import Settings


class StandInMicrophone:
    def __init__(self, inbox: queue.Queue[InboxMessage]) -> None:
        self._inbox = inbox

    def start(self, recording_number: int) -> None:
        self._inbox.put(MicOpened(recording_number))

    def stop(self, recording_number: int) -> None:
        self._inbox.put(RecordingAudio(recording_number, b""))


class StandInRecognizer:
    def transcribe(self, recording_number: int, audio: bytes, language: str) -> None:
        pass


class StandInDelivery:
    """Types spaces for real, one at a time on its own worker thread; everything else does nothing."""

    def __init__(self, keys: UbuntuKeys) -> None:
        self._keys = keys
        self._spaces_to_type: queue.Queue[None] = queue.Queue()

    def run_forever(self) -> None:
        while True:
            self._spaces_to_type.get()
            self._keys.type_space()

    def read_focused_window(self, recording_number: int) -> None:
        pass

    def deliver(self, job_number: int, window: object, text: str) -> None:
        pass

    def type_space(self) -> None:
        self._spaces_to_type.put(None)

    def copy(self, text: str) -> None:
        pass


def print_events(events_queue: queue.Queue[OutgoingEvent]) -> None:
    while True:
        print(events_queue.get(), flush=True)


def main() -> None:
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    clock = RealClock(inbox)
    keys = UbuntuKeys(inbox)
    delivery = StandInDelivery(keys)
    ports = Ports(clock=clock, microphone=StandInMicrophone(inbox), recognizer=StandInRecognizer(), delivery=delivery)
    core_loop = CoreLoop(inbox, ports, Settings())
    events_queue = core_loop.events.subscribe()

    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    core_thread = threading.Thread(target=core_loop.run_forever, name="core", daemon=True)
    delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
    listener_thread = threading.Thread(target=print_events, args=[events_queue], name="listener", daemon=True)
    keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
    for thread in [clock_thread, core_thread, delivery_thread, listener_thread, keys_thread]:
        thread.start()
    print("Tap Space to type a space, hold it to start recording, press Pause to toggle. Ctrl+C ends.", flush=True)

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
