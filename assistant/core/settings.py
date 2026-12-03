"""Every setting with its default; the settings file holds only overrides (AD-9)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# TOML allows `inf`, which would schedule a timer that never fires.
type Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False)]
# The format is in AD-4. The keys adapter checks that the key exists.
type RecordKey = Annotated[str, Field(pattern=r"(?i)^((ctrl|alt|shift|super)\+)*[^+\s]+$")]


class Settings(BaseModel):
    # Unknown keys and wrong types are rejected by name, so a typo never passes silently.
    model_config = ConfigDict(frozen=True, extra="forbid")

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    record_key: RecordKey = "ctrl+space"
    silence_stop_seconds: Seconds = 15.0
    recording_cap_seconds: Seconds = 300.0
    popup_seconds: Seconds = 5.0
    popup_position: Literal["bottom", "top"] = "bottom"
