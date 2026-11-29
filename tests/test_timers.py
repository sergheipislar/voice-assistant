from fakes import FakeClock

from assistant.core.loop import CoreLoop


def test_due_timer_runs_its_action_once(core_loop: CoreLoop, fake_clock: FakeClock) -> None:
    fired_names: list[str] = []
    core_loop.timers.schedule("hold", 0.5, lambda: fired_names.append("hold"))

    fake_clock.advance(1.0)
    core_loop.handle_waiting_messages()

    assert fired_names == ["hold"]


def test_timer_not_yet_due_does_not_run(core_loop: CoreLoop, fake_clock: FakeClock) -> None:
    fired_names: list[str] = []
    core_loop.timers.schedule("hold", 0.5, lambda: fired_names.append("hold"))

    fake_clock.advance(0.4)
    core_loop.handle_waiting_messages()

    assert fired_names == []


def test_rescheduled_timer_counts_only_the_newer_firing(core_loop: CoreLoop, fake_clock: FakeClock) -> None:
    fired_names: list[str] = []
    core_loop.timers.schedule("silence", 1.0, lambda: fired_names.append("older"))
    fake_clock.advance(1.0)
    core_loop.timers.schedule("silence", 2.0, lambda: fired_names.append("newer"))

    fake_clock.advance(1.0)
    core_loop.handle_waiting_messages()

    assert fired_names == ["newer"]


def test_cancelled_timer_counts_nothing(core_loop: CoreLoop, fake_clock: FakeClock) -> None:
    fired_names: list[str] = []
    core_loop.timers.schedule("silence", 1.0, lambda: fired_names.append("silence"))
    core_loop.timers.cancel("silence")

    fake_clock.advance(2.0)
    core_loop.handle_waiting_messages()

    assert fired_names == []


def test_firing_already_on_the_inbox_when_cancelled_counts_nothing(core_loop: CoreLoop, fake_clock: FakeClock) -> None:
    fired_names: list[str] = []
    core_loop.timers.schedule("silence", 1.0, lambda: fired_names.append("silence"))
    fake_clock.advance(1.0)
    core_loop.timers.cancel("silence")

    core_loop.handle_waiting_messages()

    assert fired_names == []
