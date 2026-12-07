"""Every setting with its default; the settings file holds only overrides (AD-9)."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from assistant.core.command_phrases import (
    BULGARIAN,
    ENGLISH,
    ROMANIAN,
    RUSSIAN,
    SPANISH,
    UKRAINIAN,
    CommandPhrases,
    Language,
)

# TOML allows `inf`, which would schedule a timer that never fires.
type Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False)]
# The format is in AD-4. The keys adapter checks that the key exists.
type RecordKey = Annotated[str, Field(pattern=r"(?i)^((ctrl|alt|shift|super)\+)*[^+\s]+$")]
type PopupPosition = Literal["bottom", "top"]
# `large-v3-turbo` is several times faster on a slow processor, with accuracy close to `large-v3` (story 11b).
type WhisperModelName = Literal["large-v3", "large-v3-turbo"]


class Commands(BaseModel):
    """One phrase table per offered language, written as `[commands.<code>]` in the settings file (AD-6)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    en: CommandPhrases = ENGLISH
    ro: CommandPhrases = ROMANIAN
    es: CommandPhrases = SPANISH
    bg: CommandPhrases = BULGARIAN
    ru: CommandPhrases = RUSSIAN
    uk: CommandPhrases = UKRAINIAN

    def by_language(self) -> dict[Language, CommandPhrases]:
        return {"en": self.en, "ro": self.ro, "es": self.es, "bg": self.bg, "ru": self.ru, "uk": self.uk}


class Settings(BaseModel):
    # Unknown keys and wrong types are rejected by name, so a typo never passes silently.
    model_config = ConfigDict(frozen=True, extra="forbid")

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    record_key: RecordKey = "ctrl+space"
    silence_stop_seconds: Seconds = 15.0
    recording_cap_seconds: Seconds = 300.0
    popup_seconds: Seconds = 5.0
    popup_position: PopupPosition = "bottom"
    commands: Commands = Commands()
    # Where `setup` downloads the Whisper model and the program loads it from. `~` is expanded by the adapter, as
    # the core reads no environment (spine, Consistency Conventions: Config).
    model_folder: Path = Path("~/.cache/huggingface/hub")
    whisper_model: WhisperModelName = "large-v3"
