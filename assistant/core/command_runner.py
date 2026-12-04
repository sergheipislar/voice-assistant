"""Runs the spoken commands: undo, send and switch language (AD-5, AD-6). Owns the language of the next recording,
the undo record and the sent flag; `TextDelivery` hands it each recognized text and each delivery answer."""

import logging
import unicodedata
from dataclasses import dataclass

from assistant.core.command_phrases import Language
from assistant.core.commands import Command, Send, SwitchLanguage, Undo, match_command
from assistant.core.events import EventAnnouncer, LanguageChanged, SendRefused, Sent, UndoDone, UndoRefused
from assistant.core.messages import Delivered, DeliveryFailed, DeliveryResult, WindowChanged
from assistant.core.settings import Commands

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PendingErase:
    window: object
    character_count: int


@dataclass(frozen=True)
class PendingEnter:
    window: object


@dataclass(frozen=True)
class UndoRecord:
    """The last text typed and not yet sent: what undo erases (AD-5)."""

    job_number: int
    window: object
    # NFC code points, as each Backspace erases one.
    character_count: int


class CommandRunner:
    def __init__(self, events: EventAnnouncer, commands: Commands) -> None:
        self._events = events
        self._phrase_tables = commands.by_language()
        # Starts as English at every run and is never saved (AD-6).
        self.language: Language = "en"
        self._undo_record: UndoRecord | None = None
        self._is_sent = False

    def match(self, text: str) -> Command | None:
        phrase_tables = [self._phrase_tables["en"], self._phrase_tables[self.language]]
        return match_command(text, phrase_tables)

    def run(self, command: Command, window: object) -> PendingErase | PendingEnter | None:
        """The delivery job the command needs, or None when it is already done."""
        match command:
            case Undo():
                return self._undo()
            case Send():
                return PendingEnter(window)
            case SwitchLanguage(language):
                self.language = language
                self._events.announce(LanguageChanged(language))
                return None

    def text_typed(self, job_number: int, window: object, text: str) -> None:
        character_count = len(unicodedata.normalize("NFC", text))
        self._undo_record = UndoRecord(job_number, window, character_count)
        self._is_sent = False

    def text_copied(self) -> None:
        self._undo_record = None
        self._is_sent = False

    def erase_answered(self, message: DeliveryResult) -> None:
        match message:
            case Delivered():
                self._undo_record = None
                self._events.announce(UndoDone())
            case WindowChanged():
                self._events.announce(UndoRefused("window changed"))
            case DeliveryFailed():
                self._undo_record = None
                self._events.announce(UndoRefused("typing failed"))

    def enter_answered(self, message: DeliveryResult) -> None:
        # A changed window leaves the undo record and sent flag as they were; a failed Enter clears the record (AD-5).
        match message:
            case Delivered():
                # With nothing typed before it, a later undo has nothing to undo rather than "already sent".
                if self._undo_record is not None:
                    self._is_sent = True
                self._undo_record = None
                self._events.announce(Sent())
            case WindowChanged():
                self._events.announce(SendRefused("window changed"))
            case DeliveryFailed():
                self._undo_record = None
                self._events.announce(SendRefused("typing failed"))

    def _undo(self) -> PendingErase | None:
        if self._undo_record is None:
            reason = "already sent" if self._is_sent else "nothing to undo"
            self._events.announce(UndoRefused(reason))
            return None
        logger.debug("erasing the text of job %d", self._undo_record.job_number)
        return PendingErase(self._undo_record.window, self._undo_record.character_count)
