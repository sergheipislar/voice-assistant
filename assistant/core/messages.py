"""Inbox messages: the only way anything outside the core loop reaches the core (AD-2)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TimerFired:
    name: str
    # Which scheduling of this timer is due; an older one is stale (AD-7).
    generation: int


# Later stories add their messages to this union.
type InboxMessage = TimerFired
