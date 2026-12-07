import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from assistant.adapters.shared.settings_file import InvalidSettingsError, load_settings
from assistant.core.command_phrases import ENGLISH
from assistant.core.settings import Settings

# What the system says when the settings file is a folder.
DIRECTORY_ERROR = "Permission denied" if sys.platform == "win32" else "Is a directory"
FULL_ROMANIAN_TABLE = """
[commands.ro]
names = ["asistent", "asistentule"]
undo = ["anulează", "anulează asta"]
send = ["trimite", "trimite acum"]
switch_language = ["schimbă limba în", "schimbă limba pe"]

[commands.ro.language_names]
en = ["engleză"]
ro = ["română"]
es = ["spaniolă"]
bg = ["bulgară"]
ru = ["rusă"]
uk = ["ucraineană"]
"""


def test_missing_settings_file_gives_all_defaults(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "settings.toml")

    assert settings == Settings()
    assert settings.log_level == "INFO"
    assert settings.record_key == "ctrl+space"
    assert settings.popup_seconds == 5.0
    assert settings.popup_position == "bottom"
    assert settings.whisper_model == "large-v3"


def test_setting_in_the_file_overrides_its_default(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text('log_level = "DEBUG"\n', encoding="utf-8")

    settings = load_settings(settings_path)

    assert settings.log_level == "DEBUG"


def test_pop_up_settings_are_read_from_the_file(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text('popup_seconds = 2\npopup_position = "top"\n', encoding="utf-8")

    settings = load_settings(settings_path)

    assert settings.popup_seconds == 2.0
    assert settings.popup_position == "top"


def test_record_key_is_read_in_any_case(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text('record_key = "CTRL+Alt+r"\n', encoding="utf-8")

    settings = load_settings(settings_path)

    assert settings.record_key == "CTRL+Alt+r"


def test_language_table_in_the_file_replaces_that_languages_defaults(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text(FULL_ROMANIAN_TABLE, encoding="utf-8")

    settings = load_settings(settings_path)

    assert settings.commands.ro.send == ("trimite", "trimite acum")
    assert settings.commands.en == ENGLISH


@pytest.mark.parametrize(
    ("settings_text", "named_in_error"),
    [
        pytest.param('log_levl = "DEBUG"\n', "log_levl", id="unknown key"),
        pytest.param("log_level = 10\n", "log_level", id="wrong type"),
        pytest.param('log_level = "LOUD"\n', "log_level", id="value not allowed"),
        pytest.param('log_level = "DEBUG\n', "line 1", id="bad toml"),
        pytest.param("silence_stop_seconds = 0\n", "silence_stop_seconds", id="zero seconds"),
        pytest.param("silence_stop_seconds = -1.0\n", "silence_stop_seconds", id="negative seconds"),
        pytest.param("recording_cap_seconds = inf\n", "recording_cap_seconds", id="infinite seconds"),
        pytest.param('record_key = "cmd+r"\n', "record_key", id="unknown modifier"),
        pytest.param('record_key = "ctrl+"\n', "record_key", id="no key"),
        pytest.param('popup_position = "left"\n', "popup_position", id="wrong popup position"),
        pytest.param('whisper_model = "small"\n', "whisper_model", id="model not offered"),
        pytest.param("popup_seconds = 0\n", "popup_seconds", id="zero popup seconds"),
        pytest.param('[commands.ro]\nnames = ["asistent"]\n', "commands.ro.undo", id="partial language table"),
        pytest.param('[commands.fr]\nnames = ["assistant"]\n', "commands.fr", id="language not offered"),
        pytest.param(
            FULL_ROMANIAN_TABLE.replace("names = ", "nmes = "), "commands.ro.nmes", id="unknown key in language table"
        ),
    ],
)
def test_invalid_settings_file_is_rejected_naming_the_problem(
    tmp_path: Path, settings_text: str, named_in_error: str
) -> None:
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text(settings_text, encoding="utf-8")

    with pytest.raises(InvalidSettingsError, match=named_in_error):
        load_settings(settings_path)


@pytest.mark.parametrize(
    ("make_unreadable", "named_in_error"),
    [
        pytest.param(lambda path: path.mkdir(), DIRECTORY_ERROR, id="path is a directory"),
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
