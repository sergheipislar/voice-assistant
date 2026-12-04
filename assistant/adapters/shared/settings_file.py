"""Reads the one settings file once at startup into the immutable settings object (AD-9)."""

import tomllib
from pathlib import Path

from pydantic import ValidationError

from assistant.core.settings import Settings

SETTINGS_PATH = Path.home() / ".config" / "voice-assistant" / "settings.toml"


class CannotRunError(Exception):
    """A failure a restart can't fix, so the program stops with exit code 2, "don't restart" (AD-12)."""


class InvalidSettingsError(CannotRunError):
    """The settings file can't be used."""


def load_settings(settings_path: Path = SETTINGS_PATH) -> Settings:
    try:
        with settings_path.open("rb") as settings_file:
            overrides = tomllib.load(settings_file)
        return Settings.model_validate(overrides)
    except FileNotFoundError:
        return Settings()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise InvalidSettingsError(f"Invalid settings in {settings_path}:\n{error}") from error
