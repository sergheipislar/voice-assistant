from assistant.core.events import RecordingStarted
from assistant.core.loop import CoreLoop


def test_each_listener_receives_an_announced_event_once(core_loop: CoreLoop) -> None:
    popup_queue = core_loop.events.subscribe()
    beeps_queue = core_loop.events.subscribe()

    core_loop.events.announce(RecordingStarted())

    for listener_queue in (popup_queue, beeps_queue):
        assert listener_queue.get_nowait() == RecordingStarted()
        assert listener_queue.empty()
