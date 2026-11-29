"""Logging to one rotating file in the user's state folder (spine, Consistency Conventions: Logging)."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FOLDER = Path.home() / ".local" / "state" / "voice-assistant"
LOG_FORMAT = "%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s"


def set_up_logging(log_level: str, log_folder: Path = LOG_FOLDER) -> None:
    log_folder.mkdir(parents=True, exist_ok=True)
    log_handler = RotatingFileHandler(
        log_folder / "voice-assistant.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    log_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.addHandler(log_handler)
