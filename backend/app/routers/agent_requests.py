"""What the coding agent asked or proposed about a work item, and the answers."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_integration_configs
from app.routers.tasks import _assigned_cache
from app.services.authoring import asking, hands

logger = logging.getLogger(__name__)

router = APIRouter()


def _taken() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail="Somebody has answered it already"
    )


def _open(db: Session, owner_id: int, task_key: str, *, proposal: bool) -> models.AgentInquiry:
    """The latest question, or proposed split, still waiting for the person."""
    rows = [
        row for row in asking.inquiries(db, owner_id, task_key)
        if bool(asking.parts_of(row)) is proposal
    ]
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nothing is being asked about this task",
        )
    if rows[-1].answered_at is not None:
        raise _taken()
    return rows[-1]


@router.post(
    "/answer",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Answer the agent's question",
)
async def answer_agent(
    body: schemas.AgentAnswer,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    text = body.answer.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="There is nothing to answer with",
        )
    asked = _open(db, current_user.id, body.task_key, proposal=False)
    if not asking.settle(db, asked, text, "You"):
        raise _taken()
    _assigned_cache.pop(current_user.id, None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/split",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Agree to a proposed split, or have the work written as one",
)
async def decide_split(
    body: schemas.SplitDecision,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    asked = _open(db, current_user.id, body.task_key, proposal=True)
    if not body.agree:
        if not asking.settle(db, asked, "", "You"):
            raise _taken()
    else:
        configs = get_integration_configs(db, current_user.id)
        try:
            await asking.split(db, asked, configs)
        except (hands.Busy, asking.NotConnected) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=str(exc)
            ) from None
        except Exception as exc:
            # What was opened is written down, so asking again goes on from there.
            db.rollback()
            logger.warning("Could not split %s: %s", body.task_key, exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Not every issue could be opened: {exc}",
            ) from None
    _assigned_cache.pop(current_user.id, None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
