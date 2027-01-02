"""
The record of each work item: looking back at it, adding to it, asking about it.

Everything is the signed-in account's own. A work item or note that is someone
else's is a 404, the same as one that does not exist.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_integration_configs
from app.services.chat.llm import check_llm_available
from app.services.pipeline import task_board, task_record
from app.services.pipeline.task_progress import is_finished

logger = logging.getLogger(__name__)

router = APIRouter()

HISTORY_LIMIT = 50


async def find_card(
    db: Session, owner_id: int, task_key: str, configs: dict
) -> schemas.TaskCard | None:
    """
    The work item's card, from the board just loaded or a fresh one. None when
    it is not on the board or the board cannot be built: the record answers
    without it.
    """
    from app.routers.tasks import _cached_board

    try:
        board = _cached_board(db, owner_id) or await task_board.build(
            db, owner_id=owner_id, integration_configs=configs
        )
    except Exception:
        logger.warning("Could not build the board for %s", task_key, exc_info=True)
        return None
    wanted = task_key.lower()
    return next(
        (
            card for card in (*board.needs_you, *board.in_flight, *board.recently_done)
            if card.key.lower() == wanted
        ),
        None,
    )


async def answer_about(
    db: Session,
    user: models.User,
    conversation: models.Conversation,
    history: list[tuple[str, str]],
    message: str,
) -> str:
    """The reply in a conversation about one work item, saved like any other."""
    # Also binds the account's own model settings.
    configs = get_integration_configs(db, user.id)
    ready, why = await check_llm_available()
    if not ready:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=why)
    key = conversation.task_key
    try:
        card = await find_card(db, user.id, key, configs)
        known = task_record.known(
            db, owner_id=user.id, ticket_key=key, zone=user.timezone, card=card
        )
        reply = await task_record.answer(known, history, message, user.timezone)
    except Exception as e:
        logger.exception("Answering about %s failed for user %s", key, user.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error processing request. Check server logs for details.",
        ) from e
    crud.add_message(db=db, conversation_id=conversation.id, role="assistant", content=reply)
    return reply


@router.get("/history", response_model=list[schemas.PastTask])
async def history(
    q: str = "",
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[schemas.PastTask]:
    """Every work item there has been, newest first, whether or not it is on the board."""
    wanted = q.strip().lower()
    return [
        schemas.PastTask(
            key=row.ticket_key, title=row.title, url=row.url or "", status=row.status,
            finished=is_finished(row.status), seen_at=row.seen_at,
        )
        for row in task_record.every_task(db, current_user.id)
        if wanted in row.ticket_key.lower() or wanted in row.title.lower()
    ][:HISTORY_LIMIT]


@router.post("/notes", status_code=status.HTTP_204_NO_CONTENT)
async def add_note(
    request: schemas.TaskNoteCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Keep something to be remembered. It goes to everyone who works on the item."""
    if not request.text.strip():
        raise HTTPException(status_code=422, detail="There is nothing to note")
    task_record.add_note(db, current_user.id, request.task_key, request.text)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_note(
    note_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    if not task_record.remove_note(db, current_user.id, note_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/chat", response_model=schemas.TaskChatResponse)
async def talk_about(
    request: schemas.TaskKeyRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> schemas.TaskChatResponse:
    """The conversation about one work item, made the first time."""
    row = task_record.tracked(db, current_user.id, request.task_key)
    if row is not None:
        key, title = row.ticket_key, row.title
    else:
        # On the board before the first sweep has recorded it.
        configs = get_integration_configs(db, current_user.id)
        card = await find_card(db, current_user.id, request.task_key, configs)
        if card is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        key, title = card.key, card.title
    conversation = crud.conversation_about(db, current_user.id, key, f"{key}: {title}")
    return schemas.TaskChatResponse(conversation_id=conversation.id)
