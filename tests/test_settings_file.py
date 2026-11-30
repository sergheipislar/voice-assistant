from collections.abc import Callable
from pathlib import Path

import pytest

from assistant.adapters.shared.settings_file import InvalidSettingsError, load_settings
from assistant.core.settings import Settings


def test_missing_settings_file_gives_all_defaults(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "settings.toml")

    assert settings == Settings()
    assert settings.log_level == "INFO"


def test_setting_in_the_file_overrides_its_default(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text('log_level = "DEBUG"\n')

    settings = load_settings(settings_path)

    assert settings.log_level == "DEBUG"


@pytest.mark.parametrize(
    ("settings_text", "named_in_error"),
    [
        pytest.param('log_levl = "DEBUG"\n', "log_levl", id="unknown key"),
        pytest.param("log_level = 10\n", "log_level", id="wrong type"),
        pytest.param('log_level = "LOUD"\n', "log_level", id="value not allowed"),
        pytest.param('log_level = "DEBUG\n', "line 1", id="bad toml"),
        pytest.param("hold_seconds = 0\n", "hold_seconds", id="zero seconds"),
        pytest.param("silence_stop_seconds = -1.0\n", "silence_stop_seconds", id="negative seconds"),
        pytest.param("recording_cap_seconds = inf\n", "recording_cap_seconds", id="infinite seconds"),
    ],
)
def test_invalid_settings_file_is_rejected_naming_the_problem(
    tmp_path: Path, settings_text: str, named_in_error: str
) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text(settings_text)

    with pytest.raises(InvalidSettingsError, match=named_in_error):
        load_settings(settings_path)


@pytest.mark.parametrize(
    ("make_unreadable", "named_in_error"),
    [
        pytest.param(lambda path: path.mkdir(), "Is a directory", id="path is a directory"),
        pytest.param(lambda path: path.write_bytes(b'log_level = "\xff"\n'), "utf-8", id="invalid utf-8"),
    ],
)
def test_unreadable_settings_file_is_rejected(
    tmp_path: Path, make_unreadable: Callable[[Path], object], named_in_error: str
) -> None:
    settings_path = tmp_path / "settings.toml"
    make_unreadable(settings_path)

    with pytest.raises(InvalidSettingsError, match=named_in_error):
        load_settings(settings_path)


def test_settings_cannot_change_once_read() -> None:
    settings = Settings()

    with pytest.raises(ValueError, match="frozen"):
        settings.log_level = "DEBUG"  # type: ignore[misc]
