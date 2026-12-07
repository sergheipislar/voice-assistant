"""Starts the program again after a crash on Windows, as the systemd service does on Ubuntu (AD-12). The
Startup-folder shortcut runs this file with the installed Python's own `pythonw.exe`, so no console window opens; the
`pythonw.exe` in uv's `.venv` opens one. That Python doesn't see the project's environment, so this file uses only
the standard library."""

import ctypes
import subprocess
import sys
import time
import traceback
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

# 0 is a normal stop, 2 a failure no restart can fix (AD-12).
DONT_RESTART_CODES = (0, 2)
CRASH_LIMIT = 3
CRASH_WINDOW_SECONDS = 60.0

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


class JobObjectBasicLimitInformation(ctypes.Structure):
    # Windows' JOBOBJECT_BASIC_LIMIT_INFORMATION.
    _fields_ = [
        ("per_process_user_time_limit", wintypes.LARGE_INTEGER),
        ("per_job_user_time_limit", wintypes.LARGE_INTEGER),
        ("limit_flags", wintypes.DWORD),
        ("minimum_working_set_size", ctypes.c_size_t),
        ("maximum_working_set_size", ctypes.c_size_t),
        ("active_process_limit", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority_class", wintypes.DWORD),
        ("scheduling_class", wintypes.DWORD),
    ]


class IoCounters(ctypes.Structure):
    # Windows' IO_COUNTERS.
    _fields_ = [
        ("read_operation_count", ctypes.c_ulonglong),
        ("write_operation_count", ctypes.c_ulonglong),
        ("other_operation_count", ctypes.c_ulonglong),
        ("read_transfer_count", ctypes.c_ulonglong),
        ("write_transfer_count", ctypes.c_ulonglong),
        ("other_transfer_count", ctypes.c_ulonglong),
    ]


class JobObjectExtendedLimitInformation(ctypes.Structure):
    # Windows' JOBOBJECT_EXTENDED_LIMIT_INFORMATION.
    _fields_ = [
        ("basic_limit_information", JobObjectBasicLimitInformation),
        ("io_info", IoCounters),
        ("process_memory_limit", ctypes.c_size_t),
        ("job_memory_limit", ctypes.c_size_t),
        ("peak_process_memory_used", ctypes.c_size_t),
        ("peak_job_memory_used", ctypes.c_size_t),
    ]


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
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

    def end_children_with_this_process() -> None:
        """Puts this process in a new job that ends every process in it once this one ends, so ending the wrapper
        (Task Manager) ends the program too. The programs it starts join the job by themselves."""
        # Never closed: Windows closes the handle when this process ends, however it ends, and that closes the job.
        job = kernel32.CreateJobObjectW(None, None)
        if job is None:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = JobObjectExtendedLimitInformation()
        limits.basic_limit_information.limit_flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        is_set = kernel32.SetInformationJobObject(
            job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
        )
        if not is_set:
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())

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
        """`pythonw.exe <this file> <program> <output file>`."""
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
