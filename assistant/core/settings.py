"""Every setting with its default; the settings file holds only overrides (AD-9)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# TOML allows `inf`, which would schedule a timer that never fires.
type Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Settings(BaseModel):
    # Unknown keys and wrong types are rejected by name, so a typo never passes silently.
    model_config = ConfigDict(frozen=True, extra="forbid")

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    hold_seconds: Seconds = 0.5
    silence_stop_seconds: Seconds = 15.0
    recording_cap_seconds: Seconds = 300.0
