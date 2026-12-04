import pytest

from assistant.core.command_phrases import ENGLISH, ROMANIAN, RUSSIAN, CommandPhrases, Language
from assistant.core.commands import Command, Send, SwitchLanguage, Undo, match_command, normalize
from assistant.core.settings import Commands


def spoken_commands(table: CommandPhrases) -> list[tuple[str, Command]]:
    """Every name with every phrase of the table, written as Whisper might, with the command each one says."""
    commands: list[tuple[str, Command]] = []
    for name in table.names:
        spoken_name = name.capitalize()
        commands.extend((f"{spoken_name}, {phrase}.", Undo()) for phrase in table.undo)
        commands.extend((f"{spoken_name}, {phrase}.", Send()) for phrase in table.send)
        switches = spoken_switches(table)
        commands.extend((f"{spoken_name}, {switch}.", SwitchLanguage(language)) for switch, language in switches)
    return commands


def spoken_switches(table: CommandPhrases) -> list[tuple[str, Language]]:
    switches: list[tuple[str, Language]] = []
    for switch_phrase in table.switch_language:
        for language, spoken_names in table.language_names.items():
            switches.extend((f"{switch_phrase} {spoken_name}", language) for spoken_name in spoken_names)
    return switches


DEFAULT_TABLES = Commands().by_language()


@pytest.mark.parametrize("table", [pytest.param(table, id=code) for code, table in DEFAULT_TABLES.items()])
def test_every_default_phrase_is_matched(table: CommandPhrases) -> None:
    for text, command in spoken_commands(table):
        assert match_command(text, [ENGLISH, table]) == command, text


@pytest.mark.parametrize(
    ("text", "phrase_tables", "command"),
    [
        pytest.param("Assistant, send.", [ENGLISH], Send(), id="punctuation"),
        pytest.param("Assistant, sent.", [ENGLISH], Send(), id="send-heard-as-sent"),
        pytest.param("ASSISTANT SEND", [ENGLISH], Send(), id="capitals"),
        pytest.param("Assistant...   undo   that!", [ENGLISH], Undo(), id="extra-spaces"),
        pytest.param("Assistant undo", [ENGLISH], Undo(), id="short-undo"),
        pytest.param(
            "Assistant, switch language to Romanian.", [ENGLISH], SwitchLanguage("ro"), id="switch-to-romanian"
        ),
        pytest.param("Assistant, change language to English.", [ENGLISH], SwitchLanguage("en"), id="change-language"),
        pytest.param("Ассистент, отправь.", [ENGLISH, RUSSIAN], Send(), id="russian-send"),
        pytest.param("Asistent, schimbă limba în rusă.", [ENGLISH, ROMANIAN], SwitchLanguage("ru"), id="romanian"),
        pytest.param("Asistentule, anulează.", [ENGLISH, ROMANIAN], Undo(), id="romanian-second-name"),
        pytest.param("Assistant, send.", [ENGLISH, ROMANIAN], Send(), id="english-still-matches-in-romanian"),
        pytest.param("Asistent, trimite.", [ENGLISH, ROMANIAN], Send(), id="romanian-send"),
    ],
)
def test_command_is_matched(text: str, phrase_tables: list[CommandPhrases], command: Command) -> None:
    assert match_command(text, phrase_tables) == command


def test_romanian_cedilla_matches_the_comma_below() -> None:
    cedilla_romanian = ROMANIAN.model_copy(update={"undo": ("anulează aşa",)})

    assert match_command("Asistent, anulează aşa.", [cedilla_romanian]) == Undo()
    assert match_command("Asistent, anulează așa.", [cedilla_romanian]) == Undo()


@pytest.mark.parametrize(
    ("text", "phrase_tables"),
    [
        pytest.param("Assistant, open the browser.", [ENGLISH], id="unknown-command"),
        pytest.param("Send it now.", [ENGLISH], id="no-name"),
        pytest.param("Assistant, send it now.", [ENGLISH], id="phrase-with-more-words"),
        pytest.param("Assistant", [ENGLISH], id="name-alone"),
        pytest.param("Assistants send", [ENGLISH], id="name-is-a-whole-word"),
        pytest.param("Please, assistant, send.", [ENGLISH], id="name-not-first"),
        pytest.param("Assistant, switch language to Klingon.", [ENGLISH], id="unknown-language"),
        pytest.param("Assistant, switch language to.", [ENGLISH], id="no-language"),
        pytest.param("Asistent, trimite.", [ENGLISH], id="romanian-not-checked-in-english"),
        pytest.param("Ассистент, отправь.", [ENGLISH, ROMANIAN], id="russian-not-checked-in-romanian"),
    ],
)
def test_near_miss_is_not_a_command(text: str, phrase_tables: list[CommandPhrases]) -> None:
    assert match_command(text, phrase_tables) is None


@pytest.mark.parametrize(
    ("text", "normalized"),
    [
        pytest.param("Hello, World!", "hello world", id="punctuation-and-capitals"),
        pytest.param("  a\t\nb  ", "a b", id="whitespace"),
        pytest.param("ŞŢ şţ", "șț șț", id="cedilla"),
        pytest.param("ă", "ă", id="nfc"),
    ],
)
def test_normalize(text: str, normalized: str) -> None:
    assert normalize(text) == normalized
