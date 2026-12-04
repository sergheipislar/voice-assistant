"""The supervisor's stop path (AD-12), with threads that fail on purpose and the process exit replaced."""

import logging
import os
import threading
from dataclasses import dataclass, field
from typing import NoReturn

import pytest
from fakes import ProcessEndedError

from assistant.adapters.shared.settings_file import CannotRunError, InvalidSettingsError
from assistant.adapters.shared.supervisor import Supervisor


@dataclass
class Stopped:
    exit_code: int
    shown_reasons: list[str]
    is_keys_released: bool


@pytest.fixture
def supervisor(monkeypatch: pytest.MonkeyPatch) -> Supervisor:
    def end_process(exit_code: int) -> NoReturn:
        raise ProcessEndedError(exit_code)

    monkeypatch.setattr(os, "_exit", end_process)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    the_supervisor = Supervisor()
    the_supervisor.install_thread_exception_hook()
    return the_supervisor


@dataclass
class KeysRelease:
    calls: list[str] = field(default_factory=list)

    def release(self) -> None:
        self.calls.append("release")


def stop(supervisor: Supervisor) -> Stopped:
    keys_release = KeysRelease()
    supervisor.release_keys_when_stopping(keys_release.release)
    shown_reasons: list[str] = []
    with pytest.raises(ProcessEndedError) as ended:
        supervisor.stop(shown_reasons.append)
    return Stopped(ended.value.exit_code, shown_reasons, keys_release.calls == ["release"])


def fail_in_a_thread(error: Exception) -> None:
    def raise_error() -> None:
        raise error

    failing_thread = threading.Thread(target=raise_error, name="failing", daemon=True)
    failing_thread.start()
    failing_thread.join()


@pytest.mark.parametrize(
    ("error", "exit_code", "reason"),
    [
        pytest.param(RuntimeError("microphone gone"), 1, "RuntimeError: microphone gone", id="crash"),
        pytest.param(CannotRunError("already running"), 2, "already running", id="cannot run"),
        pytest.param(InvalidSettingsError("record_key: no such key"), 2, "record_key: no such key", id="settings"),
    ],
)
def test_an_exception_in_any_thread_stops_with_its_exit_code_showing_the_reason(
    supervisor: Supervisor, error: Exception, exit_code: int, reason: str
) -> None:
    fail_in_a_thread(error)

    assert supervisor.is_stop_requested()
    assert stop(supervisor) == Stopped(exit_code, [reason], is_keys_released=True)


def test_a_crash_traceback_goes_to_the_log_and_standard_error(
    supervisor: Supervisor, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    fail_in_a_thread(RuntimeError("microphone gone"))

    with caplog.at_level(logging.ERROR):
        stop(supervisor)

    assert "Traceback" in caplog.text
    assert "in raise_error" in caplog.text
    assert "in raise_error" in capsys.readouterr().err


def test_a_normal_stop_releases_the_keys_and_shows_nothing(
    supervisor: Supervisor, capsys: pytest.CaptureFixture[str]
) -> None:
    supervisor.request_stop(0, "stopped by Ctrl+C")

    assert stop(supervisor) == Stopped(0, [], is_keys_released=True)
    assert capsys.readouterr().err == "stopped by Ctrl+C\n"


def test_the_first_stop_asked_for_wins(supervisor: Supervisor) -> None:
    supervisor.request_stop(0, "stopped by the terminate signal")
    fail_in_a_thread(RuntimeError("microphone gone"))

    assert stop(supervisor).exit_code == 0


def test_a_failing_stop_step_still_ends_the_process_with_the_asked_code(supervisor: Supervisor) -> None:
    supervisor.request_stop(1, "crash")

    def fail_to_show(reason: str) -> None:
        raise RuntimeError("the pop-up is gone")

    with pytest.raises(ProcessEndedError) as ended:
        supervisor.stop(fail_to_show)

    assert ended.value.exit_code == 1
