import queue

import pytest
from fakes import FakeClock

from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage


@pytest.fixture
def inbox() -> queue.Queue[InboxMessage]:
    return queue.Queue()


@pytest.fixture
def fake_clock(inbox: queue.Queue[InboxMessage]) -> FakeClock:
    return FakeClock(inbox)


@pytest.fixture
def core_loop(inbox: queue.Queue[InboxMessage], fake_clock: FakeClock) -> CoreLoop:
    return CoreLoop(inbox, fake_clock)
