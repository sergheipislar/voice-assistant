"""The spoken name and command phrases of each offered language, with the default wording for all six (AD-6).
The shape lives here beside its defaults, so `settings.py` can import both."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type Language = Literal["en", "ro", "es", "bg", "ru", "uk"]


class CommandPhrases(BaseModel):
    # Every key is required: a language written in the settings file replaces that language's whole table.
    model_config = ConfigDict(frozen=True, extra="forbid")

    names: tuple[str, ...]
    undo: tuple[str, ...]
    send: tuple[str, ...]
    switch_language: tuple[str, ...]
    language_names: dict[Language, tuple[str, ...]]


ENGLISH = CommandPhrases(
    names=("assistant",),
    undo=("undo that", "undo"),
    send=("send", "sent"),
    switch_language=("switch language to", "change language to"),
    language_names={
        "en": ("english",),
        "ro": ("romanian",),
        "es": ("spanish",),
        "bg": ("bulgarian",),
        "ru": ("russian",),
        "uk": ("ukrainian",),
    },
)

ROMANIAN = CommandPhrases(
    names=("asistent", "asistentule"),
    undo=("anulează", "anulează asta"),
    send=("trimite",),
    switch_language=("schimbă limba în", "schimbă limba pe"),
    language_names={
        "en": ("engleză",),
        "ro": ("română",),
        "es": ("spaniolă",),
        "bg": ("bulgară",),
        "ru": ("rusă",),
        "uk": ("ucraineană",),
    },
)

SPANISH = CommandPhrases(
    names=("asistente",),
    undo=("deshaz eso", "deshacer", "deshaz"),
    send=("envía", "enviar"),
    switch_language=("cambia el idioma a", "cambiar idioma a"),
    language_names={
        "en": ("inglés",),
        "ro": ("rumano",),
        "es": ("español",),
        "bg": ("búlgaro",),
        "ru": ("ruso",),
        "uk": ("ucraniano",),
    },
)

BULGARIAN = CommandPhrases(
    names=("асистент", "асистенте"),
    undo=("отмени това", "отмени"),
    send=("изпрати",),
    switch_language=("смени езика на",),
    language_names={
        "en": ("английски",),
        "ro": ("румънски",),
        "es": ("испански",),
        "bg": ("български",),
        "ru": ("руски",),
        "uk": ("украински",),
    },
)

RUSSIAN = CommandPhrases(
    names=("ассистент",),
    undo=("отмени это", "отмени"),
    send=("отправь", "отправить"),
    switch_language=("смени язык на", "переключи язык на"),
    language_names={
        "en": ("английский",),
        "ro": ("румынский",),
        "es": ("испанский",),
        "bg": ("болгарский",),
        "ru": ("русский",),
        "uk": ("украинский",),
    },
)

# "Зміни мову на" takes the accusative ("англійську"), but the speaker or Whisper may use either form, so both are
# listed.
UKRAINIAN = CommandPhrases(
    names=("асистенте", "асистент"),
    undo=("скасуй це", "скасуй"),
    send=("надішли", "відправ"),
    switch_language=("зміни мову на",),
    language_names={
        "en": ("англійську", "англійська"),
        "ro": ("румунську", "румунська"),
        "es": ("іспанську", "іспанська"),
        "bg": ("болгарську", "болгарська"),
        "ru": ("російську", "російська"),
        "uk": ("українську", "українська"),
    },
)
