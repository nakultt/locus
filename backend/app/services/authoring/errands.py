"""Placeholder: the signatures the other parts are written against."""

from __future__ import annotations

from sqlalchemy.orm import Session


def queue(
    db: Session,
    *,
    owner_id: int,
    ticket_key: str,
    kind: str,
    repo: str = "",
    pr_number: int = 0,
    said: str | None = None,
) -> None:
    """
    Leave the coding agent a request: checks | conflict | deploy | start.

    Whether it may act is decided when the request is taken up. Never fails the
    work that queued it.
    """


async def run_forever() -> None:
    return None
