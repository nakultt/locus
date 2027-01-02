"""
The coding agent's queue.

A failed check or an answered question only leaves a row here. Writing code
takes many minutes, so each row is claimed and run in a task of its own.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models
from app.core.database import SessionLocal
from app.core.dependencies import get_integration_configs
from app.services.authoring import agent_runtime, hands

logger = logging.getLogger(__name__)

LOOK_SECONDS = 5
# The errand kinds that answer something that broke, and the trigger each records.
TRIGGERS = {"checks": "checks_failed", "conflict": "conflict", "deploy": "deploy_failed"}

# Kept so the event loop does not drop a run that nothing else refers to.
_runs: set[asyncio.Task] = set()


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
    if not ticket_key:
        return
    try:
        db.add(models.AgentErrand(
            owner_id=owner_id, ticket_key=ticket_key, kind=kind,
            repo=repo, pr_number=pr_number, said=said, state="queued",
        ))
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("The coding agent was not told about %s: %s", ticket_key, exc)


def _written_now(db: Session, owner_id: int, ticket_key: str) -> bool:
    """A run on the item, in this process or, by its attempt row, in another."""
    if hands.busy(owner_id, ticket_key):
        return True
    return db.query(models.AuthoringAttempt.id).filter(
        models.AuthoringAttempt.owner_id == owner_id,
        func.lower(models.AuthoringAttempt.ticket_key) == ticket_key.lower(),
        models.AuthoringAttempt.state == "running",
    ).first() is not None


def claim(db: Session) -> list[tuple[int, int, str]]:
    """
    Take the waiting requests that may start now, oldest first, as
    (id, owner, work item). Each comes with its place already held.
    """
    taken: list[tuple[int, int, str]] = []
    limits: dict[int, int] = {}
    waiting = (
        db.query(
            models.AgentErrand.id,
            models.AgentErrand.owner_id,
            models.AgentErrand.ticket_key,
        )
        .filter(models.AgentErrand.state == "queued")
        .order_by(models.AgentErrand.id)
        .all()
    )
    for errand_id, owner_id, ticket_key in waiting:
        if owner_id not in limits:
            agent_runtime.bind_for_user(db, owner_id)
            limits[owner_id] = agent_runtime.at_once()
        if hands.count(owner_id) >= limits[owner_id]:
            continue
        if _written_now(db, owner_id, ticket_key):
            continue
        # Conditional, so two processes cannot both win one row.
        won = (
            db.query(models.AgentErrand)
            .filter(
                models.AgentErrand.id == errand_id,
                models.AgentErrand.state == "queued",
            )
            .update({"state": "running"}, synchronize_session=False)
        )
        db.commit()
        if won and hands.take(owner_id, ticket_key):
            taken.append((errand_id, owner_id, ticket_key))
    return taken


async def run(errand_id: int, owner_id: int, ticket_key: str) -> None:
    """Act on one claimed request, then drop it."""
    hands.adopt(owner_id, ticket_key)
    db = SessionLocal()
    try:
        row = db.get(models.AgentErrand, errand_id)
        if row is not None:
            await _act(db, row, get_integration_configs(db, owner_id))
    except Exception:
        db.rollback()
        logger.exception("The agent could not work on %s", ticket_key)
    finally:
        try:
            db.query(models.AgentErrand).filter(
                models.AgentErrand.id == errand_id
            ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
            hands.release(owner_id, ticket_key)


async def _act(db: Session, row: models.AgentErrand, integration_configs: dict) -> None:
    # Imported here: the flow queues errands of its own.
    from app.services.authoring import authoring_flow

    if row.kind == "start":
        await authoring_flow.start_for_key(
            db, owner_id=row.owner_id, ticket_key=row.ticket_key,
            integration_configs=integration_configs,
        )
        return

    trigger = TRIGGERS.get(row.kind)
    if trigger is None:
        logger.warning("Unknown request for the agent: %s", row.kind)
        return
    await authoring_flow.repair(
        db, owner_id=row.owner_id, repo=row.repo, pr_number=row.pr_number,
        ticket_key=row.ticket_key, trigger=trigger, failure=row.said,
        integration_configs=integration_configs,
    )


def drop_started() -> int:
    """
    Those a previous process was in the middle of are dropped, not run again:
    the attempt may be spent, and a run nobody watched could open a pull request
    from half a piece of work.
    """
    db = SessionLocal()
    try:
        dropped = db.query(models.AgentErrand).filter(
            models.AgentErrand.state == "running"
        ).delete(synchronize_session=False)
        db.commit()
        return dropped
    finally:
        db.close()


def start_waiting() -> list[asyncio.Task]:
    """Start a task for every request that may run now."""
    db = SessionLocal()
    try:
        claimed = claim(db)
    finally:
        db.close()
    started = []
    for errand in claimed:
        task = asyncio.create_task(run(*errand))
        _runs.add(task)
        task.add_done_callback(_runs.discard)
        started.append(task)
    return started


async def run_forever() -> None:
    try:
        drop_started()
    except Exception:
        logger.exception("Could not clear the agent's interrupted requests")
    while True:
        try:
            start_waiting()
        except Exception:
            logger.exception("The agent's queue failed")
        await asyncio.sleep(LOOK_SECONDS)
