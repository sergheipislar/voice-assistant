import queue
import threading

import pytest

from assistant.adapters.shared.clock import RealClock
from assistant.core.messages import InboxMessage, TimerFired


def test_real_clock_posts_a_due_timer_to_the_inbox_once() -> None:
    inbox: queue.Queue[InboxMessage] = queue.Queue()
    clock = RealClock(inbox)
    clock_thread = threading.Thread(target=clock.run_forever, name="clock", daemon=True)
    clock_thread.start()

    clock.schedule("hold", clock.now() + 0.05, generation=1)

    assert inbox.get(timeout=2) == TimerFired("hold", 1)
    with pytest.raises(queue.Empty):
        inbox.get(timeout=0.2)
