"""When the Windows restart wrapper starts the program again (AD-12): a plain rule, so it runs on every system."""

import pytest

from assistant.adapters.windows.restart_wrapper import is_restart_wanted


@pytest.mark.parametrize(
    ("exit_code", "earlier_crash_times", "now", "is_wanted"),
    [
        pytest.param(0, [], 100.0, False, id="normal stop"),
        pytest.param(2, [], 100.0, False, id="don't restart"),
        pytest.param(1, [], 100.0, True, id="first crash"),
        pytest.param(3, [], 100.0, True, id="any other exit code"),
        pytest.param(1, [90.0], 100.0, True, id="second crash"),
        pytest.param(1, [50.0, 90.0], 100.0, False, id="third crash within 60 s"),
        pytest.param(1, [40.0, 90.0], 100.0, False, id="third crash at 60 s"),
        pytest.param(1, [30.0, 90.0], 100.0, True, id="first crash older than 60 s"),
        pytest.param(1, [10.0, 20.0, 30.0], 100.0, True, id="earlier crashes all older than 60 s"),
    ],
)
def test_restart_follows_the_exit_code_and_the_crashes_of_the_last_minute(
    exit_code: int, earlier_crash_times: list[float], now: float, is_wanted: bool
) -> None:
    assert is_restart_wanted(exit_code, earlier_crash_times, now) == is_wanted
