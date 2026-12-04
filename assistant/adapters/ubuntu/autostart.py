"""Start at login on Ubuntu: a systemd user service, written by `voice-assistant setup` (AD-12)."""

import subprocess
from pathlib import Path

SERVICE_NAME = "voice-assistant.service"
SERVICE_PATH = Path.home() / ".config" / "systemd" / "user" / SERVICE_NAME


def service_text(program_path: Path) -> str:
    return f"""[Unit]
Description=voice-assistant: typing by voice
PartOf=graphical-session.target
After=graphical-session.target
Requisite=graphical-session.target
StartLimitBurst=3
StartLimitIntervalSec=60

[Service]
ExecStart={program_path}
Restart=on-failure
RestartPreventExitStatus=2
RestartSec=3
TimeoutStopSec=5

[Install]
WantedBy=graphical-session.target
"""


def install_autostart(program_path: Path, service_path: Path = SERVICE_PATH) -> None:
    """Writes the service, enables it and (re)starts it, unless it is already written, enabled and running."""
    wanted_text = service_text(program_path)
    is_written = service_path.exists() and service_path.read_text() == wanted_text
    if is_written and is_service("is-enabled") and is_service("is-active"):
        print(f"Start at login is already set up: {service_path}")
        return
    if not is_written:
        service_path.parent.mkdir(parents=True, exist_ok=True)
        service_path.write_text(wanted_text)
    run_systemctl("daemon-reload")
    run_systemctl("enable", SERVICE_NAME)
    # Restart also starts a stopped service, and replaces one still running from an older service file.
    run_systemctl("restart", SERVICE_NAME)
    print(f"Start at login is set up, and the program started: {service_path}")


def remove_autostart(service_path: Path = SERVICE_PATH) -> None:
    if not service_path.exists():
        print("Start at login is not set up, nothing to remove.")
        return
    run_systemctl("disable", "--now", SERVICE_NAME)
    service_path.unlink()
    run_systemctl("daemon-reload")
    print(f"Start at login is removed: {service_path}")


def is_service(state_check: str) -> bool:
    """`state_check` is a systemctl question such as `is-enabled` or `is-active`."""
    answer = subprocess.run(["systemctl", "--user", state_check, "--quiet", SERVICE_NAME], check=False)
    return answer.returncode == 0


def run_systemctl(*arguments: str) -> None:
    subprocess.run(["systemctl", "--user", *arguments], check=True)
