"""
Which work items are being written now.

Two runs on one work item would undo each other. In memory, because it is a fact
about this process: a row left behind by a dead one must not hold an item.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar

_held: set[tuple[int, str]] = set()
# What the current task already holds, so that a run started from the queue does
# not wait on the place the queue reserved for it.
_mine: ContextVar[tuple[int, str] | None] = ContextVar("authoring_hand", default=None)

WAIT_SECONDS = 1.0


class Busy(RuntimeError):
    """The work item is being written by another run."""


def _key(owner_id: int, ticket_key: str) -> tuple[int, str]:
    return owner_id, ticket_key.lower()


def busy(owner_id: int, ticket_key: str) -> bool:
    return _key(owner_id, ticket_key) in _held


def count(owner_id: int) -> int:
    return sum(1 for owner, _ in _held if owner == owner_id)


def take(owner_id: int, ticket_key: str) -> bool:
    key = _key(owner_id, ticket_key)
    if key in _held:
        return False
    _held.add(key)
    return True


def release(owner_id: int, ticket_key: str) -> None:
    _held.discard(_key(owner_id, ticket_key))


def adopt(owner_id: int, ticket_key: str) -> None:
    """Call inside the task that runs on a place taken with `take`."""
    _mine.set(_key(owner_id, ticket_key))


@asynccontextmanager
async def holding(owner_id: int, ticket_key: str, *, wait: bool = False):
    """
    Hold one work item for the length of a run.

    `wait` is for an event that must not be lost, such as a reviewer asking for
    changes while a run is going. A click is told it is busy instead.
    """
    key = _key(owner_id, ticket_key)
    if _mine.get() == key:
        yield
        return
    while not take(owner_id, ticket_key):
        if not wait:
            raise Busy("The agent is already writing this work item")
        await asyncio.sleep(WAIT_SECONDS)
    token = _mine.set(key)
    try:
        yield
    finally:
        _mine.reset(token)
        release(owner_id, ticket_key)
