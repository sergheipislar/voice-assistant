"""Starts the program again after a crash on Windows, as the systemd service does on Ubuntu. The Startup-folder
shortcut runs it with `pythonw.exe`, so no console window opens (AD-12)."""

import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    from assistant.adapters.windows.job_object import end_children_with_this_process

# 0 is a normal stop, 2 a failure no restart can fix (AD-12).
DONT_RESTART_CODES = (0, 2)
CRASH_LIMIT = 3
CRASH_WINDOW_SECONDS = 60.0


def is_restart_wanted(exit_code: int, earlier_crash_times: list[float], now: float) -> bool:
    """Whether the program, which just ended with `exit_code`, starts again. Times are in seconds, from
    `time.monotonic()`."""
    if exit_code in DONT_RESTART_CODES:
        return False
    recent_crash_times = [crash_time for crash_time in earlier_crash_times if now - crash_time <= CRASH_WINDOW_SECONDS]
    # This crash counts too.
    return len(recent_crash_times) + 1 < CRASH_LIMIT


def write_line(output_file: Path, line: str) -> None:
    with output_file.open("a", encoding="utf-8") as output:
        output.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} restart wrapper: {line}\n")


if sys.platform == "win32":

    def run_program(program: Path, output_file: Path) -> int:
        with output_file.open("ab") as output:
            finished = subprocess.run(
                [str(program)],
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
        return finished.returncode

    def run_with_restarts(program: Path, output_file: Path) -> None:
        crash_times: list[float] = []
        while True:
            exit_code = run_program(program, output_file)
            now = time.monotonic()
            if is_restart_wanted(exit_code, crash_times, now):
                write_line(output_file, f"the program ended with exit code {exit_code}, starting it again")
                crash_times.append(now)
                continue
            if exit_code not in DONT_RESTART_CODES:
                write_line(
                    output_file,
                    f"the program ended with exit code {exit_code}, {CRASH_LIMIT} crashes within "
                    f"{CRASH_WINDOW_SECONDS:.0f} s: not starting it again",
                )
            return

    def main() -> None:
        """`pythonw.exe -m assistant.adapters.windows.restart_wrapper <program> <output file>`."""
        program = Path(sys.argv[1])
        output_file = Path(sys.argv[2])
        output_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            end_children_with_this_process()
            run_with_restarts(program, output_file)
        except Exception:
            # `pythonw.exe` has no standard error: the output file is the only place the reason can go.
            write_line(output_file, f"failed, ending:\n{traceback.format_exc()}")
            raise

    if __name__ == "__main__":
        main()
