"""Starts the program in the start order of AD-12, wiring the core to this system's adapters, or runs
`voice-assistant setup`."""

import argparse
import logging
import queue
import signal
import sys
import threading
from pathlib import Path
from typing import NoReturn

from assistant.adapters.shared import beeps
from assistant.adapters.shared.clock import RealClock
from assistant.adapters.shared.log_file import set_up_logging
from assistant.adapters.shared.microphone import Microphone
from assistant.adapters.shared.popup import Popup
from assistant.adapters.shared.settings_file import CannotRunError, InvalidSettingsError, load_settings
from assistant.adapters.shared.supervisor import Supervisor
from assistant.adapters.shared.whisper import MODEL_NAME, Whisper, download_model, is_model_present
from assistant.adapters.ubuntu.autostart import install_autostart, remove_autostart
from assistant.adapters.ubuntu.clipboard import UbuntuClipboard
from assistant.adapters.ubuntu.delivery import UbuntuDelivery
from assistant.adapters.ubuntu.keys import UbuntuKeys
from assistant.adapters.ubuntu.monitors import monitor_under_pointer
from assistant.adapters.ubuntu.single_copy import hold_single_copy_lock
from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage
from assistant.core.ports import Ports
from assistant.core.settings import Settings

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(prog="voice-assistant", description="Types what you say into the focused window.")
    subcommands = parser.add_subparsers(dest="command")
    setup_parser = subcommands.add_parser("setup", help="download the speech model and start the program at login")
    autostart_choice = setup_parser.add_mutually_exclusive_group()
    autostart_choice.add_argument("--no-autostart", action="store_true", help="leave out start at login")
    autostart_choice.add_argument("--remove-autostart", action="store_true", help="only remove start at login")
    arguments = parser.parse_args()
    if arguments.command is None:
        run()
    elif arguments.remove_autostart:
        remove_autostart()
    else:
        set_up(is_autostart_wanted=not arguments.no_autostart)


def set_up(is_autostart_wanted: bool) -> None:
    try:
        settings = load_settings()
    except InvalidSettingsError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    if is_model_present(settings.model_folder):
        print(f"The model {MODEL_NAME} is already downloaded in {settings.model_folder}")
    else:
        print(f"Downloading the model {MODEL_NAME} into {settings.model_folder}")
        download_model(settings.model_folder)
    if is_autostart_wanted:
        # The program of the environment running setup, so the service runs this project's copy.
        install_autostart(Path(sys.prefix) / "bin" / "voice-assistant")


def run() -> NoReturn:
    # The supervisor prints every stop reason itself: logging must not print it again before its file exists.
    logging.lastResort = None
    supervisor = Supervisor()
    supervisor.install_thread_exception_hook()
    signal.signal(signal.SIGINT, lambda signal_number, frame: supervisor.request_stop(0, "stopped by Ctrl+C"))
    signal.signal(
        signal.SIGTERM, lambda signal_number, frame: supervisor.request_stop(0, "stopped by the terminate signal")
    )
    popup = Popup(supervisor, monitor_under_pointer)
    try:
        start(supervisor, popup)
    except Exception as error:
        supervisor.request_stop_for(error)
    popup.run_forever()
    supervisor.stop(popup.show_reason)


def start(supervisor: Supervisor, popup: Popup) -> None:
    """The start order after the pop-up (AD-12). A failed step raises, and the supervisor stops the program."""
    settings = load_settings()
    set_up_logging(settings.log_level)
    hold_single_copy_lock()
    if not is_model_present(settings.model_folder):
        raise CannotRunError("model not found, run setup")
    keys, threads = wire_threads(settings, supervisor, popup)
    supervisor.release_keys_when_stopping(keys.release)
    for thread in threads:
        thread.start()
    logger.info("started")
    print(f"Press {settings.record_key} to start recording, and again to stop. Ctrl+C ends.", flush=True)


def wire_threads(settings: Settings, supervisor: Supervisor, popup: Popup) -> tuple[UbuntuKeys, list[threading.Thread]]:
    """The keys module, and every thread in the order they start: the key grab last (AD-12). The pop-up listens on
    the calling main thread (AD-10)."""
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    clock = RealClock(inbox)
    keys = UbuntuKeys(inbox, settings.record_key, supervisor)
    clipboard = UbuntuClipboard()
    delivery = UbuntuDelivery(inbox, keys, clipboard)
    microphone = Microphone(inbox)
    whisper = Whisper(inbox, settings.model_folder, "int8", 8)
    ports = Ports(clock=clock, microphone=microphone, recognizer=whisper, delivery=delivery)
    core_loop = CoreLoop(inbox, ports, settings)
    popup.listen(core_loop.events.subscribe(), settings.popup_position)
    beeps_events = core_loop.events.subscribe()

    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    core_thread = threading.Thread(target=core_loop.run_forever, name="core", daemon=True)
    delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
    clipboard_thread = threading.Thread(target=clipboard.run_forever, name="clipboard", daemon=True)
    microphone_thread = threading.Thread(target=microphone.run_forever, name="microphone", daemon=True)
    whisper_thread = threading.Thread(target=whisper.run_forever, name="whisper", daemon=True)
    beeps_thread = threading.Thread(target=beeps.run_forever, args=[beeps_events], name="beeps", daemon=True)
    keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
    return keys, [
        clock_thread,
        core_thread,
        delivery_thread,
        clipboard_thread,
        microphone_thread,
        whisper_thread,
        beeps_thread,
        keys_thread,
    ]
