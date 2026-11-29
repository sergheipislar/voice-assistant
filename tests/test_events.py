from dataclasses import dataclass

from assistant.core.events import OutgoingEvent
from assistant.core.loop import CoreLoop


@dataclass(frozen=True)
class SomethingHappened(OutgoingEvent):
    """An event used only by these tests; story 1 has no real events yet."""


def test_each_listener_receives_an_announced_event_once(core_loop: CoreLoop) -> None:
    popup_queue = core_loop.events.subscribe()
    beeps_queue = core_loop.events.subscribe()

    core_loop.events.announce(SomethingHappened())

    for listener_queue in (popup_queue, beeps_queue):
        assert listener_queue.get_nowait() == SomethingHappened()
        assert listener_queue.empty()
