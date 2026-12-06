"""The single-copy lock on Windows: a named mutex (AD-10), tried twice in a program of its own."""

import subprocess
import sys

TRY_THE_LOCK_TWICE = (
    "from assistant.adapters.windows.single_copy import hold_single_copy_lock; "
    "hold_single_copy_lock(); hold_single_copy_lock()"
)


def test_a_second_hold_of_the_lock_finds_the_program_already_running() -> None:
    finished = subprocess.run(
        [sys.executable, "-c", TRY_THE_LOCK_TWICE], capture_output=True, text=True, timeout=30, check=False
    )

    assert finished.returncode != 0
    assert "CannotRunError: already running" in finished.stderr
