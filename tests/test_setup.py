"""`voice-assistant setup` when the model download fails (AD-12), on every system, with the download replaced."""

import sys
from pathlib import Path

import pytest

from assistant import main
from assistant.core.settings import WhisperModelName


@pytest.mark.parametrize(
    ("model_name", "model_cache_folder"),
    [
        pytest.param("large-v3", "models--Systran--faster-whisper-large-v3", id="large-v3"),
        pytest.param("large-v3-turbo", "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo", id="large-v3-turbo"),
    ],
)
def test_a_failed_download_says_where_to_copy_the_model_and_sets_up_nothing_more(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    model_name: WhisperModelName,
    model_cache_folder: str,
) -> None:
    model_folder = tmp_path / "models"
    settings_path = tmp_path / "settings.toml"
    # A TOML literal string, so the backslashes of a Windows path stay as they are.
    settings_path.write_text(f"model_folder = '{model_folder}'\nwhisper_model = \"{model_name}\"\n")
    autostart_calls: list[tuple[object, ...]] = []

    def refuse_download(model_folder: Path, model_name: WhisperModelName) -> None:
        raise OSError("[SSL: SSLV3_ALERT_HANDSHAKE_FAILURE]")

    monkeypatch.setattr(main, "SETTINGS_PATH", settings_path)
    monkeypatch.setattr(main, "download_model", refuse_download)
    monkeypatch.setattr(main, "install_autostart", lambda *arguments: autostart_calls.append(arguments))

    with pytest.raises(SystemExit) as ended:
        main.set_up(is_autostart_wanted=True)

    assert ended.value.code == 1
    assert capsys.readouterr().err.splitlines() == [
        "The download failed: [SSL: SSLV3_ALERT_HANDSHAKE_FAILURE]",
        f"Copy the folder {model_cache_folder} by hand into {model_folder}, then run setup again.",
    ]
    assert autostart_calls == []


@pytest.fixture
def autostart_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    """The arguments of each `install_autostart` call, which only records here, with the model present."""
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(main, "SETTINGS_PATH", tmp_path / "settings.toml")
    monkeypatch.setattr(main, "is_model_present", lambda model_folder, model_name: True)
    monkeypatch.setattr(main, "install_autostart", lambda *arguments: calls.append(arguments))
    return calls


def test_start_at_login_runs_this_environments_program(autostart_calls: list[tuple[object, ...]]) -> None:
    main.set_up(is_autostart_wanted=True)

    if sys.platform == "win32":
        expected_arguments: tuple[object, ...] = (
            Path(sys.prefix) / "Scripts" / "voice-assistant.exe",
            main.LOG_FOLDER / "output.log",
        )
    else:
        expected_arguments = (Path(sys.prefix) / "bin" / "voice-assistant",)
    assert autostart_calls == [expected_arguments]


def test_no_autostart_leaves_out_start_at_login(autostart_calls: list[tuple[object, ...]]) -> None:
    main.set_up(is_autostart_wanted=False)

    assert autostart_calls == []
