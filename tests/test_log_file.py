import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from assistant.adapters.shared.log_file import set_up_logging


@pytest.fixture
def restored_root_logger() -> Iterator[logging.Logger]:
    root_logger = logging.getLogger()
    level_before = root_logger.level
    handlers_before = list(root_logger.handlers)
    yield root_logger
    for added_handler in [handler for handler in root_logger.handlers if handler not in handlers_before]:
        root_logger.removeHandler(added_handler)
        added_handler.close()
    root_logger.setLevel(level_before)


def test_log_level_setting_reaches_the_log_file(tmp_path: Path, restored_root_logger: logging.Logger) -> None:
    set_up_logging("DEBUG", tmp_path)

    logging.getLogger("assistant.test").debug("heard some text")

    assert restored_root_logger.level == logging.DEBUG
    assert "heard some text" in (tmp_path / "voice-assistant.log").read_text()
