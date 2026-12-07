"""The Windows restart wrapper (AD-12), running a fake program that ends with the exit codes a test gives it, one per
run."""

import ctypes
import re
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

# mypy checks the rest of this file only with `--platform win32`; pytest collects it only on Windows (conftest).
assert sys.platform == "win32"

from assistant.adapters.windows import restart_wrapper

# Writes its process id to the runs file, then ends with the exit code of its run, or waits for a minute.
FAKE_PROGRAM = """
import os
import sys
import time
from pathlib import Path

runs_file = Path(sys.argv[1])
with runs_file.open("a") as runs:
    runs.write(f"{os.getpid()}\\n")
run_number = len(runs_file.read_text().splitlines())
print(f"fake program, run {run_number}", flush=True)
exit_code = sys.argv[2].split(",")[run_number - 1]
if exit_code == "wait":
    time.sleep(60)
sys.exit(int(exit_code))
"""
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
STARTING_AGAIN = "restart wrapper: the program ended with exit code 1, starting it again"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def write_fake_program(folder: Path, exit_codes: str) -> Path:
    """A `.cmd` file, since the wrapper takes one program with no arguments of its own."""
    script_path = folder / "fake_program.py"
    script_path.write_text(FAKE_PROGRAM)
    program_path = folder / "fake_program.cmd"
    program_path.write_text(
        f'@"{sys.executable}" "{script_path}" "{folder / "runs"}" {exit_codes}\n@exit /b %errorlevel%\n'
    )
    return program_path


def wrapper_command(program_path: Path, output_file: Path) -> list[str]:
    """Run as the shortcut runs it: the file itself, with the installed Python outside the project's environment."""
    installed_python = Path(sys.base_prefix) / "python.exe"
    return [str(installed_python), restart_wrapper.__file__, str(program_path), str(output_file)]


def output_without_times(output_file: Path) -> list[str]:
    return [re.sub(r"^\S+ \S+ (restart wrapper: )", r"\1", line) for line in output_file.read_text().splitlines()]


def wait_for_the_first_run(runs_file: Path) -> int:
    """The process id of the program's first run, once it has started."""
    deadline = time.monotonic() + 30
    while not runs_file.exists() or not runs_file.read_text():
        assert time.monotonic() < deadline, "the program never started"
        time.sleep(0.1)
    return int(runs_file.read_text().splitlines()[0])


def has_process_ended(process_id: int) -> bool:
    process = kernel32.OpenProcess(SYNCHRONIZE, False, process_id)
    if process is None:
        return True
    try:
        return bool(kernel32.WaitForSingleObject(process, 5000) == WAIT_OBJECT_0)
    finally:
        kernel32.CloseHandle(process)


@pytest.mark.parametrize(
    ("exit_codes", "expected_output"),
    [
        pytest.param("0", ["fake program, run 1"], id="normal stop"),
        pytest.param("2", ["fake program, run 1"], id="don't restart"),
        pytest.param("1,0", ["fake program, run 1", STARTING_AGAIN, "fake program, run 2"], id="restart after a crash"),
        pytest.param(
            "1,1,1",
            [
                "fake program, run 1",
                STARTING_AGAIN,
                "fake program, run 2",
                STARTING_AGAIN,
                "fake program, run 3",
                "restart wrapper: the program ended with exit code 1, 3 crashes within 60 s: not starting it again",
            ],
            id="gives up on the third crash",
        ),
    ],
)
def test_the_wrapper_restarts_the_program_only_after_a_crash(
    tmp_path: Path, exit_codes: str, expected_output: list[str]
) -> None:
    output_file = tmp_path / "local" / "voice-assistant" / "output.log"

    subprocess.run(wrapper_command(write_fake_program(tmp_path, exit_codes), output_file), check=True, timeout=60)

    assert output_without_times(output_file) == expected_output


def test_ending_the_wrapper_ends_the_program(tmp_path: Path) -> None:
    program_path = write_fake_program(tmp_path, "wait")
    wrapper = subprocess.Popen(wrapper_command(program_path, tmp_path / "output.log"))
    try:
        program_process_id = wait_for_the_first_run(tmp_path / "runs")
    finally:
        # As Task Manager's "End task" does.
        wrapper.kill()
        wrapper.wait()

    assert has_process_ended(program_process_id)


def test_a_wrapper_failure_is_written_to_the_output_file(tmp_path: Path) -> None:
    output_file = tmp_path / "output.log"

    finished = subprocess.run(wrapper_command(tmp_path / "no-such-program.exe", output_file), timeout=60)

    assert finished.returncode != 0
    assert "FileNotFoundError" in output_file.read_text()
