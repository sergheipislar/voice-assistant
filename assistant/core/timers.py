"""The core's side of the clock: counts generations per timer name, so stale firings are ignored (AD-7)."""

import logging
from collections.abc import Callable

from assistant.core.messages import TimerFired
from assistant.core.ports import ClockPort

logger = logging.getLogger(__name__)


class Timers:
    def __init__(self, clock: ClockPort) -> None:
        self._clock = clock
        self._generations: dict[str, int] = {}
        self._actions: dict[str, Callable[[], None]] = {}

    def schedule(self, name: str, at: float, action: Callable[[], None]) -> None:
        """Run `action` on the core loop when the timer is due. Rescheduling replaces the earlier one."""
        generation = self._next_generation(name)
        self._actions[name] = action
        self._clock.schedule(name, at, generation)

    def cancel(self, name: str) -> None:
        self._next_generation(name)
        self._actions.pop(name, None)
        self._clock.cancel(name)

    def handle(self, fired: TimerFired) -> None:
        # A firing may already be on the inbox when its timer is rescheduled or cancelled.
        if fired.generation != self._generations.get(fired.name):
            logger.debug("ignored stale timer %s (generation %d)", fired.name, fired.generation)
            return
        action = self._actions.pop(fired.name)
        action()

    def _next_generation(self, name: str) -> int:
        generation = self._generations.get(name, 0) + 1
        self._generations[name] = generation
        return generation
