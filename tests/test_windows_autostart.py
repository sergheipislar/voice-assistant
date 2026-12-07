"""The Startup-folder shortcut `voice-assistant setup` writes on Windows (AD-12), in a Startup folder of the test's
own."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from assistant.adapters.windows import restart_wrapper
from assistant.adapters.windows.autostart import install_autostart, remove_autostart, write_shortcut

PROGRAM = Path(sys.prefix) / "Scripts" / "voice-assistant.exe"
READ_SHORTCUT_SCRIPT = (
    "$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SHORTCUT_PATH); "
    "$shortcut.TargetPath; "
    "$shortcut.Arguments"
)


def read_shortcut(shortcut_path: Path) -> list[str]:
    """The shortcut's target and arguments, as Windows reads them back."""
    finished = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", READ_SHORTCUT_SCRIPT],
        env={**os.environ, "SHORTCUT_PATH": str(shortcut_path)},
        capture_output=True,
        text=True,
        check=True,
    )
    return finished.stdout.splitlines()


@pytest.fixture
def started_files(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """What setup started with `os.startfile`, which only records here."""
    started: list[Path] = []
    monkeypatch.setattr(os, "startfile", started.append)
    return started


def test_the_shortcut_runs_the_restart_wrapper_with_the_installed_pythons_pythonw(tmp_path: Path) -> None:
    shortcut_path = tmp_path / "Startup" / "voice-assistant.lnk"
    shortcut_path.parent.mkdir()
    output_file = tmp_path / "local data" / "voice-assistant" / "output.log"

    write_shortcut(shortcut_path, PROGRAM, output_file)

    assert read_shortcut(shortcut_path) == [
        str(Path(sys.base_prefix) / "pythonw.exe"),
        f'"{restart_wrapper.__file__}" "{PROGRAM}" "{output_file}"',
    ]


def test_installing_writes_the_shortcut_and_starts_it(tmp_path: Path, started_files: list[Path]) -> None:
    shortcut_path = tmp_path / "voice-assistant.lnk"

    install_autostart(PROGRAM, tmp_path / "output.log", shortcut_path)

    assert shortcut_path.exists()
    assert started_files == [shortcut_path]


def test_installing_again_says_it_is_set_up_and_starts_nothing(
    tmp_path: Path, started_files: list[Path], capsys: pytest.CaptureFixture[str]
) -> None:
    shortcut_path = tmp_path / "voice-assistant.lnk"
    write_shortcut(shortcut_path, PROGRAM, tmp_path / "output.log")

    install_autostart(PROGRAM, tmp_path / "output.log", shortcut_path)

    assert capsys.readouterr().out == f"Start at login is already set up: {shortcut_path}\n"
    assert started_files == []


def test_removing_deletes_the_shortcut(tmp_path: Path) -> None:
    shortcut_path = tmp_path / "voice-assistant.lnk"
    write_shortcut(shortcut_path, PROGRAM, tmp_path / "output.log")

    remove_autostart(shortcut_path)

    assert not shortcut_path.exists()


def test_removing_a_shortcut_never_set_up_says_so(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    remove_autostart(tmp_path / "voice-assistant.lnk")

    assert capsys.readouterr().out == "Start at login is not set up, nothing to remove.\n"
