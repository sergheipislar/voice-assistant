"""Starts the program: reads settings, sets up logging, wires the core to this system's adapters and runs."""

import logging
import queue
import sys
import threading

from assistant.adapters.shared.clock import RealClock
from assistant.adapters.shared.log_file import set_up_logging
from assistant.adapters.shared.settings_file import InvalidSettingsError, load_settings
from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage

logger = logging.getLogger(__name__)


def main() -> None:
    try:
        settings = load_settings()
    except InvalidSettingsError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    set_up_logging(settings.log_level)

    inbox: queue.Queue[InboxMessage] = queue.Queue()
    clock = RealClock(inbox)
    core_loop = CoreLoop(inbox, clock)
    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    core_loop_thread = threading.Thread(target=core_loop.run_forever, name="core-loop", daemon=True)
    clock_thread.start()
    core_loop_thread.start()
    logger.info("started")

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        logger.info("stopped by Ctrl+C")
