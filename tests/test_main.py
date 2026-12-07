"""The start order and its failures (AD-12), each in a program of its own on a private, invisible X server (Xvfb).
Each failure shows its reason in the pop-up for 3 s before the program ends."""

import fcntl
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fakes import place_fake_model
from x_server import needs_x_server, start_xvfb

pytestmark = needs_x_server

RUN_MAIN = "from assistant.main import main; main()"


@pytest.fixture(scope="module")
def display_name() -> Iterator[str]:
    xvfb, name = start_xvfb()
    yield name
    xvfb.terminate()
    xvfb.wait()


def write_settings(home: Path, settings_text: str) -> None:
    settings_folder = home / ".config" / "voice-assistant"
    settings_folder.mkdir(parents=True)
    (settings_folder / "settings.toml").write_text(settings_text)


def run_main(home: Path, display_name: str) -> subprocess.CompletedProcess[str]:
    environment = {"HOME": str(home), "DISPLAY": display_name, "XDG_RUNTIME_DIR": str(home)}
    return subprocess.run([sys.executable, "-c", RUN_MAIN], env=environment, capture_output=True, text=True, timeout=30)


def test_invalid_settings_stop_the_start_with_exit_code_2(tmp_path: Path, display_name: str) -> None:
    write_settings(tmp_path, 'log_levl = "DEBUG"\n')

    finished = run_main(tmp_path, display_name)

    assert finished.returncode == 2
    assert "log_levl" in finished.stderr
    assert not (tmp_path / ".local" / "state" / "voice-assistant").exists()


def test_a_second_copy_stops_with_exit_code_2_as_already_running(tmp_path: Path, display_name: str) -> None:
    with (tmp_path / "voice-assistant.lock").open("w") as lock_held_by_the_first_copy:
        fcntl.flock(lock_held_by_the_first_copy, fcntl.LOCK_EX | fcntl.LOCK_NB)

        finished = run_main(tmp_path, display_name)

    assert finished.returncode == 2
    assert finished.stderr.strip() == "already running"


def test_a_missing_model_stops_with_exit_code_2_asking_for_setup(tmp_path: Path, display_name: str) -> None:
    write_settings(tmp_path, f'model_folder = "{tmp_path / "models"}"\n')

    finished = run_main(tmp_path, display_name)

    assert finished.returncode == 2
    assert finished.stderr.strip() == "model not found, run setup"


def test_only_the_chosen_model_counts_as_present(tmp_path: Path, display_name: str) -> None:
    write_settings(tmp_path, f'model_folder = "{tmp_path / "models"}"\nwhisper_model = "large-v3-turbo"\n')
    place_fake_model(tmp_path / "models", "large-v3")

    finished = run_main(tmp_path, display_name)

    assert finished.returncode == 2
    assert finished.stderr.strip() == "model not found, run setup"


def test_an_unknown_record_key_stops_the_start_with_exit_code_2(tmp_path: Path, display_name: str) -> None:
    write_settings(tmp_path, 'record_key = "ctrl+nosuchkey"\n')
    place_fake_model(tmp_path / ".cache" / "huggingface" / "hub")

    finished = run_main(tmp_path, display_name)

    assert finished.returncode == 2
    assert "record_key" in finished.stderr
