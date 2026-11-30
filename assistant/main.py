"""Starts the program: reads settings, sets up logging, wires the core to this system's adapters and runs."""

import logging
import sys
import threading

from assistant.adapters.shared.log_file import set_up_logging
from assistant.adapters.shared.settings_file import InvalidSettingsError, load_settings

logger = logging.getLogger(__name__)


def main() -> None:
    try:
        settings = load_settings()
    except InvalidSettingsError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    set_up_logging(settings.log_level)
    # The clock and the core loop start once real adapters are wired to them (story 5).
    logger.info("started")

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        logger.info("stopped by Ctrl+C")
