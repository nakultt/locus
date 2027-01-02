"""Placeholder: the signatures the other parts are written against."""

from __future__ import annotations

from enum import Enum

from sqlalchemy.orm import Session


class Reader(str, Enum):
    """Who a brief is for, which decides what is left out of it."""
    reviewer = "reviewer"
    agent = "agent"
    person = "person"
    colleague = "colleague"


async def gather(
    db: Session, *, owner_id: int, ticket_key: str, integration_configs: dict
) -> None:
    """Read what is new about one work item: comments, Slack, documents."""


def brief(
    db: Session,
    *,
    owner_id: int,
    ticket_key: str | None,
    repo: str = "",
    pr_number: int = 0,
    reader: Reader = Reader.reviewer,
) -> str:
    """What this work is meant to do and how it has gone."""
    return ""


def description(db: Session, *, owner_id: int, ticket_key: str) -> str | None:
    """The work item's own text, in the words of whoever filed it."""
    return None


async def sweep_once() -> int:
    return 0
