"""Try the Ubuntu keys and speech by hand: the real clock, core loop, keys, microphone, Whisper and beeps, with a
stand-in delivery that types only spaces. Deleted in story 5."""

import queue
import threading

from assistant.adapters.shared import beeps
from assistant.adapters.shared.clock import RealClock
from assistant.adapters.shared.microphone import Microphone
from assistant.adapters.shared.whisper import Whisper
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.core.events import OutgoingEvent
from assistant.core.loop import CoreLoop
from assistant.core.messages import Delivered, FocusedWindow, InboxMessage
from assistant.core.ports import Ports
from assistant.core.settings import Settings


class StandInDelivery:
    """Types spaces for real, one at a time on its own worker thread. Text is never typed, only answered as
    delivered, so the core announces `TextTyped`."""

    def __init__(self, inbox: queue.Queue[InboxMessage], keys: UbuntuKeys) -> None:
        self._inbox = inbox
        self._keys = keys
        self._spaces_to_type: queue.Queue[None] = queue.Queue()

    def run_forever(self) -> None:
        while True:
            self._spaces_to_type.get()
            self._keys.type_space()

    def read_focused_window(self, recording_number: int) -> None:
        self._inbox.put(FocusedWindow(recording_number, window="stand-in window"))

    def deliver(self, job_number: int, window: object, text: str) -> None:
        self._inbox.put(Delivered(job_number))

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
    microphone = Microphone(inbox)
    whisper = Whisper(inbox, "large-v3", "int8", 8)
    delivery = StandInDelivery(inbox, keys)
    ports = Ports(clock=clock, microphone=microphone, recognizer=whisper, delivery=delivery)
    core_loop = CoreLoop(inbox, ports, Settings())
    events_queue = core_loop.events.subscribe()
    beeps_queue = core_loop.events.subscribe()

    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    core_thread = threading.Thread(target=core_loop.run_forever, name="core", daemon=True)
    delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
    microphone_thread = threading.Thread(target=microphone.run_forever, name="microphone", daemon=True)
    whisper_thread = threading.Thread(target=whisper.run_forever, name="whisper", daemon=True)
    listener_thread = threading.Thread(target=print_events, args=[events_queue], name="listener", daemon=True)
    beeps_thread = threading.Thread(target=beeps.run_forever, args=[beeps_queue], name="beeps", daemon=True)
    keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
    threads = [
        clock_thread,
        core_thread,
        delivery_thread,
        microphone_thread,
        whisper_thread,
        listener_thread,
        beeps_thread,
        keys_thread,
    ]
    for thread in threads:
        thread.start()
    print("Tap Space to type a space, hold it to start recording, press Pause to toggle. Ctrl+C ends.", flush=True)

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
