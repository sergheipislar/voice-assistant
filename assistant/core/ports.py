"""Interfaces the core owns and adapters implement (AD-1). Calls never block (AD-2)."""

from typing import Protocol


class ClockPort(Protocol):
    """Time and timers (AD-7). A due timer arrives on the inbox as `TimerFired(name, generation)`."""

    def now(self) -> float:
        """Seconds on a clock that only moves forward."""
        ...

    def schedule(self, name: str, at: float, generation: int) -> None:
        """Replaces any pending timer with the same name."""
        ...

    def cancel(self, name: str) -> None: ...
