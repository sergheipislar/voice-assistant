"""Starts the program: reads settings, sets up logging, wires the core to this system's adapters and runs."""

import logging
import queue
import signal
import sys
import threading

from assistant.adapters.shared import beeps
from assistant.adapters.shared.clock import RealClock
from assistant.adapters.shared.log_file import set_up_logging
from assistant.adapters.shared.microphone import Microphone
from assistant.adapters.shared.popup import Popup
from assistant.adapters.shared.settings_file import InvalidSettingsError, load_settings
from assistant.adapters.shared.whisper import Whisper
from assistant.adapters.ubuntu.clipboard import UbuntuClipboard
from assistant.adapters.ubuntu.delivery import UbuntuDelivery
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.adapters.ubuntu.monitors import monitor_under_pointer
from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage
from assistant.core.ports import Ports
from assistant.core.settings import Settings

logger = logging.getLogger(__name__)


def main() -> None:
    try:
        settings = load_settings()
        set_up_logging(settings.log_level)
        popup, threads = wire_threads(settings)
    except InvalidSettingsError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    for thread in threads:
        thread.start()
    signal.signal(signal.SIGINT, lambda signal_number, frame: popup.close())
    logger.info("started")
    print(f"Press {settings.record_key} to start recording, and again to stop. Ctrl+C ends.", flush=True)

    popup.run_forever()
    logger.info("stopped by Ctrl+C")


def wire_threads(settings: Settings) -> tuple[Popup, list[threading.Thread]]:
    """The pop-up, on the calling main thread (AD-10), and every other thread in the order they start: the key grab
    last (AD-12)."""
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    clock = RealClock(inbox)
    keys = UbuntuKeys(inbox, settings.record_key)
    clipboard = UbuntuClipboard()
    delivery = UbuntuDelivery(inbox, keys, clipboard)
    microphone = Microphone(inbox)
    whisper = Whisper(inbox, "large-v3", "int8", 8)
    ports = Ports(clock=clock, microphone=microphone, recognizer=whisper, delivery=delivery)
    core_loop = CoreLoop(inbox, ports, settings)
    popup = Popup(core_loop.events.subscribe(), settings, monitor_under_pointer)
    beeps_events = core_loop.events.subscribe()

    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    core_thread = threading.Thread(target=core_loop.run_forever, name="core", daemon=True)
    delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
    clipboard_thread = threading.Thread(target=clipboard.run_forever, name="clipboard", daemon=True)
    microphone_thread = threading.Thread(target=microphone.run_forever, name="microphone", daemon=True)
    whisper_thread = threading.Thread(target=whisper.run_forever, name="whisper", daemon=True)
    beeps_thread = threading.Thread(target=beeps.run_forever, args=[beeps_events], name="beeps", daemon=True)
    keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
    return popup, [
        clock_thread,
        core_thread,
        delivery_thread,
        clipboard_thread,
        microphone_thread,
        whisper_thread,
        beeps_thread,
        keys_thread,
    ]
