"""Starts the program in the start order of AD-12, wiring the core to this system's adapters, or runs
`voice-assistant setup`."""

import argparse
import logging
import os
import queue
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from assistant.adapters.shared import beeps
from assistant.adapters.shared.clock import RealClock
from assistant.adapters.shared.log_file import set_up_logging
from assistant.adapters.shared.microphone import Microphone
from assistant.adapters.shared.popup import Popup
from assistant.adapters.shared.settings_file import CannotRunError, InvalidSettingsError, load_settings
from assistant.adapters.shared.supervisor import Supervisor
from assistant.adapters.shared.whisper import Whisper, download_model, is_model_present, model_cache_folder_name
from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage
from assistant.core.ports import DeliveryPort, Ports
from assistant.core.settings import Settings, WhisperModelName

if sys.platform == "win32":
    from assistant.adapters.windows.autostart import install_autostart, remove_autostart
    from assistant.adapters.windows.delivery import WindowsDelivery
    from assistant.adapters.windows.keys import WindowsKeys
    from assistant.adapters.windows.popup_window import monitor_under_pointer, never_take_focus
    from assistant.adapters.windows.single_copy import hold_single_copy_lock
else:
    from assistant.adapters.ubuntu.autostart import install_autostart, remove_autostart
    from assistant.adapters.ubuntu.clipboard import UbuntuClipboard
    from assistant.adapters.ubuntu.delivery import UbuntuDelivery
    from assistant.adapters.ubuntu.keys import UbuntuKeys
    from assistant.adapters.ubuntu.monitors import monitor_under_pointer, never_take_focus
    from assistant.adapters.ubuntu.single_copy import hold_single_copy_lock

logger = logging.getLogger(__name__)

# The user's settings and state folders (AD-9; spine, Consistency Conventions: Logging).
if sys.platform == "win32":
    SETTINGS_PATH = Path(os.environ["APPDATA"]) / "voice-assistant" / "settings.toml"
    LOG_FOLDER = Path(os.environ["LOCALAPPDATA"]) / "voice-assistant"
else:
    SETTINGS_PATH = Path.home() / ".config" / "voice-assistant" / "settings.toml"
    LOG_FOLDER = Path.home() / ".local" / "state" / "voice-assistant"


@dataclass(frozen=True)
class SystemAdapters:
    """The adapters that differ per system, with their threads."""

    release_keys: Callable[[], None]
    delivery: DeliveryPort
    delivery_threads: tuple[threading.Thread, ...]
    # Started last of all threads (AD-12).
    keys_thread: threading.Thread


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
        settings = load_settings(SETTINGS_PATH)
    except InvalidSettingsError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    if is_model_present(settings.model_folder, settings.whisper_model):
        print(f"The model {settings.whisper_model} is already downloaded in {settings.model_folder.expanduser()}")
    else:
        download_or_explain(settings.model_folder, settings.whisper_model)
    if not is_autostart_wanted:
        return
    # The program of the environment running setup, so the login entry runs this project's copy.
    if sys.platform == "win32":
        install_autostart(Path(sys.prefix) / "Scripts" / "voice-assistant.exe", LOG_FOLDER / "output.log")
    else:
        install_autostart(Path(sys.prefix) / "bin" / "voice-assistant")


def download_or_explain(model_folder: Path, model_name: WhisperModelName) -> None:
    """Ends setup with exit code 1 when the download fails, saying where to copy the model by hand instead."""
    print(f"Downloading the model {model_name} into {model_folder.expanduser()}")
    try:
        download_model(model_folder, model_name)
    except Exception as error:
        # Whatever the network or the disk refused: setup only reports it.
        print(f"The download failed: {error}", file=sys.stderr)
        copy_folder = model_folder.expanduser()
        print(
            f"Copy the folder {model_cache_folder_name(model_name)} by hand into {copy_folder}, then run setup again.",
            file=sys.stderr,
        )
        sys.exit(1)


def run() -> NoReturn:
    # The supervisor prints every stop reason itself: logging must not print it again before its file exists.
    logging.lastResort = None
    supervisor = Supervisor()
    supervisor.install_thread_exception_hook()
    signal.signal(signal.SIGINT, lambda signal_number, frame: supervisor.request_stop(0, "stopped by Ctrl+C"))
    if sys.platform != "win32":
        signal.signal(
            signal.SIGTERM, lambda signal_number, frame: supervisor.request_stop(0, "stopped by the terminate signal")
        )
    popup = Popup(supervisor, monitor_under_pointer, never_take_focus)
    try:
        start(supervisor, popup)
    except Exception as error:
        supervisor.request_stop_for(error)
    popup.run_forever()
    supervisor.stop(popup.show_reason)


def start(supervisor: Supervisor, popup: Popup) -> None:
    """The start order after the pop-up (AD-12). A failed step raises, and the supervisor stops the program."""
    settings = load_settings(SETTINGS_PATH)
    set_up_logging(settings.log_level, LOG_FOLDER)
    hold_single_copy_lock()
    if not is_model_present(settings.model_folder, settings.whisper_model):
        raise CannotRunError("model not found, run setup")
    release_keys, threads = wire_threads(settings, supervisor, popup)
    supervisor.release_keys_when_stopping(release_keys)
    for thread in threads:
        thread.start()
    logger.info("started")
    print(f"Press {settings.record_key} to start recording, and again to stop. Ctrl+C ends.", flush=True)


def wire_threads(
    settings: Settings, supervisor: Supervisor, popup: Popup
) -> tuple[Callable[[], None], list[threading.Thread]]:
    """The keys module's `release`, and every thread in the order they start: the key grab last (AD-12). The pop-up
    listens on the calling main thread (AD-10)."""
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    clock = RealClock(inbox)
    system = wire_system_adapters(inbox, settings.record_key, supervisor)
    microphone = Microphone(inbox)
    whisper = Whisper(inbox, settings.model_folder, settings.whisper_model, compute_type="int8", cpu_threads=8)
    ports = Ports(clock=clock, microphone=microphone, recognizer=whisper, delivery=system.delivery)
    core_loop = CoreLoop(inbox, ports, settings)
    popup.listen(core_loop.events.subscribe(), settings.popup_position)
    beeps_events = core_loop.events.subscribe()

    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    core_thread = threading.Thread(target=core_loop.run_forever, name="core", daemon=True)
    microphone_thread = threading.Thread(target=microphone.run_forever, name="microphone", daemon=True)
    whisper_thread = threading.Thread(target=whisper.run_forever, name="whisper", daemon=True)
    beeps_thread = threading.Thread(target=beeps.run_forever, args=[beeps_events], name="beeps", daemon=True)
    return system.release_keys, [
        clock_thread,
        core_thread,
        *system.delivery_threads,
        microphone_thread,
        whisper_thread,
        beeps_thread,
        system.keys_thread,
    ]


if sys.platform == "win32":

    def wire_system_adapters(
        inbox: queue.Queue[InboxMessage], record_key: str, supervisor: Supervisor
    ) -> SystemAdapters:
        # Takes `supervisor` only to match the Ubuntu version: Windows keys have no connection to lose.
        keys = WindowsKeys(inbox, record_key)
        delivery = WindowsDelivery(inbox)
        delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
        keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
        return SystemAdapters(keys.release, delivery, (delivery_thread,), keys_thread)

else:

    def wire_system_adapters(
        inbox: queue.Queue[InboxMessage], record_key: str, supervisor: Supervisor
    ) -> SystemAdapters:
        keys = UbuntuKeys(inbox, record_key, supervisor)
        clipboard = UbuntuClipboard()
        delivery = UbuntuDelivery(inbox, keys, clipboard)
        delivery_thread = threading.Thread(target=delivery.run_forever, name="delivery", daemon=True)
        clipboard_thread = threading.Thread(target=clipboard.run_forever, name="clipboard", daemon=True)
        keys_thread = threading.Thread(target=keys.run_forever, name="keys", daemon=True)
        return SystemAdapters(keys.release, delivery, (delivery_thread, clipboard_thread), keys_thread)
