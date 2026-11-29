"""The core loop: the one thread that reads the inbox and owns all core state (AD-2)."""

import queue

from assistant.core.events import EventAnnouncer
from assistant.core.messages import InboxMessage
from assistant.core.ports import ClockPort
from assistant.core.timers import Timers


class CoreLoop:
    def __init__(self, inbox: queue.Queue[InboxMessage], clock: ClockPort) -> None:
        self._inbox = inbox
        self.timers = Timers(clock)
        self.events = EventAnnouncer()

    def run_forever(self) -> None:
        while True:
            message = self._inbox.get()
            self._handle(message)

    def handle_waiting_messages(self) -> None:
        """Handle the messages already on the inbox, then return. Lets tests drive the loop without a thread."""
        while True:
            try:
                message = self._inbox.get_nowait()
            except queue.Empty:
                return
            self._handle(message)

    def _handle(self, message: InboxMessage) -> None:
        self.timers.handle(message)
