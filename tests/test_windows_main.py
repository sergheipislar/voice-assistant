"""The start order's failures on Windows (AD-12), each in a program of its own, with the settings and log folders in
the test's own folder. Each failure shows its reason in the pop-up for 3 s before the program ends."""

import ctypes
import os
import subprocess
import sys
from pathlib import Path

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from fakes import place_fake_model
from windows_desktop import needs_desktop

from assistant.adapters.windows.single_copy import MUTEX_NAME, kernel32

pytestmark = needs_desktop

RUN_MAIN = "from assistant.main import main; main()"


def run_main(folder: Path) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "APPDATA": str(folder / "roaming"), "LOCALAPPDATA": str(folder / "local")}
    return subprocess.run([sys.executable, "-c", RUN_MAIN], env=environment, capture_output=True, text=True, timeout=30)


def write_settings(folder: Path, settings_text: str) -> None:
    settings_folder = folder / "roaming" / "voice-assistant"
    settings_folder.mkdir(parents=True)
    (settings_folder / "settings.toml").write_text(settings_text)


def test_invalid_settings_stop_the_start_with_exit_code_2(tmp_path: Path) -> None:
    write_settings(tmp_path, 'log_levl = "DEBUG"\n')

    finished = run_main(tmp_path)

    assert finished.returncode == 2
    assert "log_levl" in finished.stderr
    assert not (tmp_path / "local" / "voice-assistant").exists()


def test_a_second_copy_stops_with_exit_code_2_as_already_running(tmp_path: Path) -> None:
    mutex_of_the_first_copy = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    try:
        finished = run_main(tmp_path)
    finally:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(mutex_of_the_first_copy))

    assert finished.returncode == 2
    assert finished.stderr.strip() == "already running"


def test_an_unknown_record_key_stops_the_start_with_exit_code_2(tmp_path: Path) -> None:
    model_folder = tmp_path / "models"
    place_fake_model(model_folder)
    # A TOML literal string, so the backslashes of a Windows path stay as they are.
    write_settings(tmp_path, f"record_key = \"ctrl+nosuchkey\"\nmodel_folder = '{model_folder}'\n")

    finished = run_main(tmp_path)

    assert finished.returncode == 2
    assert "record_key" in finished.stderr
    assert (tmp_path / "local" / "voice-assistant" / "voice-assistant.log").exists()
