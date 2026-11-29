"""Every setting with its default; the settings file holds only overrides (AD-9)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Settings(BaseModel):
    # Unknown keys and wrong types are rejected by name, so a typo never passes silently.
    model_config = ConfigDict(frozen=True, extra="forbid")

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
