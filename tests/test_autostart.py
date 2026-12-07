"""`voice-assistant setup` and the systemd user service it writes (AD-12), with a fake `systemctl` that records its
calls, and a home folder of the test's own."""

import configparser
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fakes import place_fake_model

from assistant.adapters.ubuntu.autostart import install_autostart, remove_autostart, service_text

PROGRAM_PATH = Path("/project/.venv/bin/voice-assistant")
# Answers `is-enabled` as systemd would once `enable` has run, and `is-active` once `restart` has run.
FAKE_SYSTEMCTL = """#!/bin/sh
echo "$*" >> "$SYSTEMCTL_CALLS"
case "$*" in
  *is-enabled*) grep -q -- "^--user enable" "$SYSTEMCTL_CALLS" ;;
  *is-active*) grep -q -- "^--user restart" "$SYSTEMCTL_CALLS" ;;
esac
"""
RUN_SETUP = [sys.executable, "-c", "from assistant.main import main; main()", "setup"]


@pytest.fixture
def systemctl_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The file the fake `systemctl`, first on the path, writes each call's arguments to."""
    fake_programs = tmp_path / "bin"
    fake_programs.mkdir()
    fake_systemctl = fake_programs / "systemctl"
    fake_systemctl.write_text(FAKE_SYSTEMCTL)
    fake_systemctl.chmod(0o755)
    calls_path = tmp_path / "systemctl-calls"
    calls_path.touch()
    monkeypatch.setenv("PATH", f"{fake_programs}:{os.environ['PATH']}")
    monkeypatch.setenv("SYSTEMCTL_CALLS", str(calls_path))
    return calls_path


@pytest.mark.parametrize(
    ("section", "option", "value"),
    [
        pytest.param("Unit", "PartOf", "graphical-session.target", id="stops with the session"),
        pytest.param("Unit", "After", "graphical-session.target", id="starts after the session"),
        pytest.param("Unit", "Requisite", "graphical-session.target", id="runs only in the session"),
        pytest.param("Unit", "StartLimitBurst", "3", id="three starts"),
        pytest.param("Unit", "StartLimitIntervalSec", "60", id="in a minute"),
        pytest.param("Service", "ExecStart", str(PROGRAM_PATH), id="the program directly"),
        pytest.param("Service", "Restart", "on-failure", id="restart after a crash"),
        pytest.param("Service", "RestartPreventExitStatus", "2", id="not after exit code 2"),
        pytest.param("Service", "RestartSec", "3", id="after 3 seconds"),
        pytest.param("Service", "TimeoutStopSec", "5", id="stop within 5 seconds"),
        pytest.param("Install", "WantedBy", "graphical-session.target", id="starts with the session"),
    ],
)
def test_service_holds_the_settings_of_the_spine(section: str, option: str, value: str) -> None:
    service = configparser.ConfigParser()
    service.optionxform = str  # type: ignore[assignment,method-assign]
    service.read_string(service_text(PROGRAM_PATH))

    assert service[section][option] == value


def test_installing_writes_enables_and_starts_the_service_once(tmp_path: Path, systemctl_calls: Path) -> None:
    service_path = tmp_path / "user" / "voice-assistant.service"

    install_autostart(PROGRAM_PATH, service_path)
    install_autostart(PROGRAM_PATH, service_path)

    assert service_path.read_text() == service_text(PROGRAM_PATH)
    assert systemctl_calls.read_text().splitlines() == [
        "--user daemon-reload",
        "--user enable voice-assistant.service",
        "--user restart voice-assistant.service",
        "--user is-enabled --quiet voice-assistant.service",
        "--user is-active --quiet voice-assistant.service",
    ]


def test_installing_starts_a_written_and_enabled_service_that_is_not_running(
    tmp_path: Path, systemctl_calls: Path
) -> None:
    service_path = tmp_path / "voice-assistant.service"
    service_path.write_text(service_text(PROGRAM_PATH))
    systemctl_calls.write_text("--user enable voice-assistant.service\n")

    install_autostart(PROGRAM_PATH, service_path)

    assert systemctl_calls.read_text().splitlines()[-3:] == [
        "--user daemon-reload",
        "--user enable voice-assistant.service",
        "--user restart voice-assistant.service",
    ]


def test_removing_disables_and_deletes_the_service(tmp_path: Path, systemctl_calls: Path) -> None:
    service_path = tmp_path / "voice-assistant.service"
    service_path.write_text(service_text(PROGRAM_PATH))

    remove_autostart(service_path)

    assert not service_path.exists()
    assert systemctl_calls.read_text().splitlines() == [
        "--user disable --now voice-assistant.service",
        "--user daemon-reload",
    ]


def test_removing_a_service_never_set_up_calls_nothing(tmp_path: Path, systemctl_calls: Path) -> None:
    remove_autostart(tmp_path / "voice-assistant.service")

    assert systemctl_calls.read_text() == ""


def test_setup_run_again_says_both_parts_are_done_and_downloads_nothing(tmp_path: Path, systemctl_calls: Path) -> None:
    place_fake_model(tmp_path / ".cache" / "huggingface" / "hub")
    environment = {**os.environ, "HOME": str(tmp_path)}

    subprocess.run(RUN_SETUP, env=environment, check=True, timeout=30)
    second_run = subprocess.run(RUN_SETUP, env=environment, capture_output=True, text=True, check=True, timeout=30)

    assert second_run.stdout.splitlines() == [
        f"The model large-v3 is already downloaded in {tmp_path / '.cache' / 'huggingface' / 'hub'}",
        f"Start at login is already set up: {tmp_path / '.config' / 'systemd' / 'user' / 'voice-assistant.service'}",
    ]
    assert "--user restart voice-assistant.service" in systemctl_calls.read_text().splitlines()


@pytest.mark.parametrize(
    ("option", "has_service_before", "expected_calls"),
    [
        pytest.param("--no-autostart", False, [], id="no autostart"),
        pytest.param(
            "--remove-autostart",
            True,
            ["--user disable --now voice-assistant.service", "--user daemon-reload"],
            id="remove autostart",
        ),
    ],
)
def test_setup_options_leave_out_or_only_remove_the_service(
    tmp_path: Path, systemctl_calls: Path, option: str, has_service_before: bool, expected_calls: list[str]
) -> None:
    place_fake_model(tmp_path / ".cache" / "huggingface" / "hub")
    service_path = tmp_path / ".config" / "systemd" / "user" / "voice-assistant.service"
    if has_service_before:
        service_path.parent.mkdir(parents=True)
        service_path.write_text(service_text(PROGRAM_PATH))
    environment = {**os.environ, "HOME": str(tmp_path)}

    subprocess.run([*RUN_SETUP, option], env=environment, check=True, timeout=30)

    assert not service_path.exists()
    assert systemctl_calls.read_text().splitlines() == expected_calls
