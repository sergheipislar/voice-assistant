"""Tells a spoken command from text to type: the name, then exactly one command phrase (AD-6)."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from assistant.core.command_phrases import CommandPhrases, Language

# Whisper often writes Romanian ș and ț with a cedilla instead of a comma below.
CEDILLA_TO_COMMA = str.maketrans({"ş": "ș", "ţ": "ț"})
PUNCTUATION = re.compile(r"[^\w\s]")


@dataclass(frozen=True)
class Undo:
    pass


@dataclass(frozen=True)
class Send:
    pass


@dataclass(frozen=True)
class SwitchLanguage:
    language: Language


type Command = Undo | Send | SwitchLanguage


def normalize(text: str) -> str:
    """Lowercase NFC words with one space between them, punctuation dropped and cedillas made commas."""
    lowercase_text = unicodedata.normalize("NFC", text).lower().translate(CEDILLA_TO_COMMA)
    words = PUNCTUATION.sub(" ", lowercase_text).split()
    return " ".join(words)


def match_command(text: str, phrase_tables: list[CommandPhrases]) -> Command | None:
    """The command the text says, or None when it is text to type. Names and phrases may come from any table."""
    spoken = normalize(text)
    for name in normalized_phrases(table.names for table in phrase_tables):
        if not spoken.startswith(name + " "):
            continue
        command = match_command_phrase(spoken.removeprefix(name + " "), phrase_tables)
        if command is not None:
            return command
    return None


def match_command_phrase(spoken_phrase: str, phrase_tables: list[CommandPhrases]) -> Command | None:
    if spoken_phrase in normalized_phrases(table.undo for table in phrase_tables):
        return Undo()
    if spoken_phrase in normalized_phrases(table.send for table in phrase_tables):
        return Send()
    for switch_phrase in normalized_phrases(table.switch_language for table in phrase_tables):
        if not spoken_phrase.startswith(switch_phrase + " "):
            continue
        language = match_language(spoken_phrase.removeprefix(switch_phrase + " "), phrase_tables)
        if language is not None:
            return SwitchLanguage(language)
    return None


def match_language(spoken_language: str, phrase_tables: list[CommandPhrases]) -> Language | None:
    for table in phrase_tables:
        for language, spoken_names in table.language_names.items():
            if spoken_language in normalized_phrases([spoken_names]):
                return language
    return None


def normalized_phrases(phrase_lists: Iterable[tuple[str, ...]]) -> set[str]:
    """The phrases normalized the same way as the spoken text, so the settings may use any case or punctuation."""
    phrases: set[str] = set()
    for phrase_list in phrase_lists:
        phrases.update(normalize(phrase) for phrase in phrase_list)
    return phrases
