"""
Inbox Router
Slack messages written to the signed-in person, and what became of them.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.services.pipeline import inbox

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=schemas.Inbox, summary="Slack messages to you")
async def get_inbox(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> schemas.Inbox:
    return inbox.view(db, current_user.id)


@router.post("/sync", response_model=schemas.Inbox, summary="Read Slack now")
async def sync_inbox(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> schemas.Inbox:
    """
    A Slack failure is an error and never an empty inbox, which would read as
    nobody having written.
    """
    try:
        await inbox.catch_up_once(db, current_user.id)
    except Exception as e:
        db.rollback()
        logger.warning("Could not read Slack for account %s: %s", current_user.id, e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Slack could not be read: {str(e) or type(e).__name__}",
        ) from e
    return inbox.view(db, current_user.id)


@router.post(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark a message done, or waiting again",
)
async def update_note(
    note_id: int,
    update: schemas.InboxUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    if not inbox.finish(db, current_user.id, note_id, update.done):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No such message"
        )
