"""Start at login on Windows: a shortcut in the user's Startup folder that runs the restart wrapper, written by
`voice-assistant setup` (AD-12)."""

import os
import subprocess
import sys
from pathlib import Path

from assistant.adapters.windows import restart_wrapper

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

SHORTCUT_PATH = (
    Path(os.environ["APPDATA"])
    / "Microsoft"
    / "Windows"
    / "Start Menu"
    / "Programs"
    / "Startup"
    / "voice-assistant.lnk"
)
# The installed Python's own: the `pythonw.exe` in uv's `.venv` starts the console `python.exe`, which opens a
# console window.
WINDOWLESS_PYTHON = Path(sys.base_prefix) / "pythonw.exe"
# The values come in through environment variables, so no path needs quoting inside PowerShell.
WRITE_SHORTCUT_SCRIPT = (
    "$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SHORTCUT_PATH); "
    "$shortcut.TargetPath = $env:SHORTCUT_TARGET; "
    "$shortcut.Arguments = $env:SHORTCUT_ARGUMENTS; "
    "$shortcut.Save()"
)


def install_autostart(program: Path, output_file: Path, shortcut_path: Path = SHORTCUT_PATH) -> None:
    """Writes the shortcut and starts it, unless it is already there. `program` is the `voice-assistant.exe` of the
    project's environment."""
    if shortcut_path.exists():
        print(f"Start at login is already set up: {shortcut_path}")
        return
    write_shortcut(shortcut_path, program, output_file)
    os.startfile(shortcut_path)
    print(f"Start at login is set up, and the program started: {shortcut_path}")


def remove_autostart(shortcut_path: Path = SHORTCUT_PATH) -> None:
    if not shortcut_path.exists():
        print("Start at login is not set up, nothing to remove.")
        return
    shortcut_path.unlink()
    print(f"Start at login is removed: {shortcut_path}")


def write_shortcut(shortcut_path: Path, program: Path, output_file: Path) -> None:
    shortcut_values = {
        "SHORTCUT_PATH": str(shortcut_path),
        "SHORTCUT_TARGET": str(WINDOWLESS_PYTHON),
        "SHORTCUT_ARGUMENTS": f'"{restart_wrapper.__file__}" "{program}" "{output_file}"',
    }
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", WRITE_SHORTCUT_SCRIPT],
        env={**os.environ, **shortcut_values},
        check=True,
    )
