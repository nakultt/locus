"""
What the agent asked or proposed instead of writing, and what became of it.

Ask where the people who know are: on the issue and in the review channel. The
board shows it too, so a post that fails costs nothing but the reach.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from app import models
from app.services.authoring import errands, hands, notes
from app.services.integrations import github_pr
from app.services.pipeline import comms_log
from app.services.pipeline.agent_settings import resolve_settings

logger = logging.getLogger(__name__)

# How often the agent may ask about one task.
ASKS = 2

QUESTION_MARKER = "<!-- locus-question -->"

_ISSUE_KEY = re.compile(r"^([^/#\s]+/[^/#\s]+)#(\d+)$")


class NotConnected(RuntimeError):
    """There is no GitHub token to open issues with."""


def _plain(text: str) -> str:
    """A model's or a stranger's words for Slack, where <!channel> would page everyone."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def issue_of(ticket_key: str) -> tuple[str, int] | None:
    """The repository and number behind a GitHub issue key. A tracker key has neither."""
    match = _ISSUE_KEY.match(ticket_key or "")
    return (match.group(1), int(match.group(2))) if match else None


def github_token(configs: dict) -> str:
    github = configs.get("github") or {}
    return github.get("api_key") or github.get("token") or ""


def inquiries(db: Session, owner_id: int, ticket_key: str) -> list[models.AgentInquiry]:
    """Every question and proposal about one work item, oldest first."""
    return [
        row
        for row in db.query(models.AgentInquiry)
        .filter(models.AgentInquiry.owner_id == owner_id)
        .order_by(models.AgentInquiry.id)
        .all()
        if row.ticket_key.lower() == ticket_key.lower()
    ]


def parts_of(row: models.AgentInquiry) -> list[notes.Part]:
    return [notes.Part.model_validate(p) for p in json.loads(row.parts_json or "[]")]


def answers(db: Session, owner_id: int, ticket_key: str) -> list[tuple[str, str]]:
    """Each question that got an answer, and the answer."""
    return [
        (row.body, row.answer)
        for row in inquiries(db, owner_id, ticket_key)
        if not parts_of(row) and row.answer
    ]


def may_split(db: Session, owner_id: int, ticket_key: str) -> bool:
    """A split is proposed once, and a part is not split again."""
    key = ticket_key.lower()
    for part in db.query(models.TaskPart).filter(models.TaskPart.owner_id == owner_id).all():
        if key in (part.parent_key.lower(), (part.ticket_key or "").lower()):
            return False
    return not any(parts_of(row) for row in inquiries(db, owner_id, ticket_key))


def watched_repos(db: Session, owner_id: int) -> list[str]:
    rows = (
        db.query(models.RepoWebhook.repo)
        .filter(models.RepoWebhook.owner_id == owner_id, models.RepoWebhook.enabled == 1)
        .order_by(models.RepoWebhook.id)
        .all()
    )
    return [row.repo for row in rows]


def _close(db: Session, inquiry_id: int, answer: str, who: str) -> bool:
    """The first answer counts. Returns whether it was still open."""
    rows = (
        db.query(models.AgentInquiry)
        .filter(
            models.AgentInquiry.id == inquiry_id,
            models.AgentInquiry.answered_at.is_(None),
        )
        .update(
            {"answer": answer, "answered_by": who[:255], "answered_at": datetime.now(UTC)},
            synchronize_session=False,
        )
    )
    db.commit()
    return bool(rows)


def settle(db: Session, row: models.AgentInquiry, answer: str, who: str) -> bool:
    """Record the answer and have the agent write the work item now."""
    owner_id, ticket_key = row.owner_id, row.ticket_key
    if not _close(db, row.id, answer, who):
        return False
    errands.queue(db, owner_id=owner_id, ticket_key=ticket_key, kind="start")
    return True


def _store(
    db: Session, owner_id: int, ticket_key: str, body: str, parts: list[dict]
) -> models.AgentInquiry:
    """One is open at a time for a work item: a later one takes its place."""
    for row in inquiries(db, owner_id, ticket_key):
        if row.answered_at is None:
            row.answer, row.answered_at = "", datetime.now(UTC)
    row = models.AgentInquiry(
        owner_id=owner_id, ticket_key=ticket_key, body=body,
        parts_json=json.dumps(parts),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


async def post_message(config: dict, channel: str, text: str) -> tuple[str, str] | None:
    """
    Post to Slack and return (channel id, ts), which a thread is read back by.

    `post_review_notification` says only whether it went.
    """
    token = (config.get("credentials") or {}).get("bot_token") or config.get("api_key", "")
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://slack.com/api/chat.postMessage",
                headers={"Authorization": f"Bearer {token}"},
                json={"channel": channel, "text": text},
            )
            payload = response.json()
    except Exception as exc:
        logger.warning("The agent's question was not posted to Slack: %s", exc)
        return None
    if not payload.get("ok"):
        logger.warning("Slack refused the agent's question: %s", payload.get("error"))
        return None
    return payload.get("channel") or channel, payload.get("ts") or ""


async def _ask_people(
    db: Session,
    *,
    owner_id: int,
    ticket_key: str,
    text: str,
    repo: str,
    title: str,
    url: str,
    integration_configs: dict,
) -> None:
    row = _store(db, owner_id, ticket_key, text, [])
    issue = issue_of(ticket_key)
    token = github_token(integration_configs)
    if issue and token:
        body = (
            f"{QUESTION_MARKER}\n**Before I write this, I need to know:**\n\n{text}\n\n"
            "_Asked by Locus. Answer in a comment here, and it goes on._"
        )
        try:
            await github_pr.create_issue_comment(token, *issue, body)
        except Exception as exc:
            logger.warning("The question about %s is not on the issue: %s", ticket_key, exc)

    registration = registration_for(db, owner_id, issue[0] if issue else repo)
    settings = resolve_settings(db, owner_id, registration, ticket_key=ticket_key)
    channel = settings.review_slack_channel or settings.slack_channel
    if not channel or "slack" not in integration_configs:
        return

    about = f"<{url}|{ticket_key}>" if url else ticket_key
    message = (
        f":speech_balloon: *A question about* {about} {_plain(title)}\n{_plain(text)}\n\n"
        "_Reply in this thread, and the coding agent goes on._"
    )
    posted = await post_message(integration_configs["slack"], channel, message)
    if posted:
        row.slack_channel, row.slack_ts = posted
        db.commit()
    comms_log.record(
        db, owner_id=owner_id, repo=repo or (issue[0] if issue else ""), pr_number=0,
        ticket_key=ticket_key, loop="review", direction="sent", channel="slack",
        target=channel, body=message, outcome="asked" if posted else "not sent",
        succeeded=bool(posted),
    )


def registration_for(db: Session, owner_id: int, repo: str) -> models.RepoWebhook | None:
    return next(
        (
            row
            for row in db.query(models.RepoWebhook)
            .filter(models.RepoWebhook.owner_id == owner_id)
            .all()
            if row.repo.lower() == (repo or "").lower()
        ),
        None,
    )


async def after_run(
    db: Session,
    *,
    owner_id: int,
    ticket_key: str,
    result,
    repo: str,
    title: str,
    url: str,
    integration_configs: dict,
) -> None:
    """
    Take up what a run left besides code.

    Never fails the run it follows: the attempt is already recorded.
    """
    try:
        if result.questions:
            await _ask_people(
                db, owner_id=owner_id, ticket_key=ticket_key, text=result.questions,
                repo=repo, title=title, url=url, integration_configs=integration_configs,
            )
        elif result.split:
            row = _store(db, owner_id, ticket_key, "", result.split)
            settings = resolve_settings(
                db, owner_id, registration_for(db, owner_id, repo), ticket_key=ticket_key
            )
            if settings.split_without_asking:
                await split(db, row, integration_configs)
    except Exception as exc:
        db.rollback()
        logger.warning("Could not take up what the agent left on %s: %s", ticket_key, exc)


def part_body(parent: str, part: notes.Part, position: int, of: int) -> str:
    return f"{part.body}\n\n---\nPart {position + 1} of {of} of {parent}. Opened by Locus."


async def split(db: Session, row: models.AgentInquiry, integration_configs: dict) -> None:
    """
    Open an issue for each part, given to the person, which then goes the way of
    any other task. One that fails halfway goes on from there when asked again.
    """
    owner_id, parent, inquiry_id = row.owner_id, row.ticket_key, row.id
    parts = parts_of(row)
    token = github_token(integration_configs)
    if not token:
        raise NotConnected("GitHub is not connected, so no issue could be opened")

    # Held, so that two clicks cannot open every issue twice.
    async with hands.holding(owner_id, parent):
        db.refresh(row)
        if row.answered_at is not None:
            return
        me = await github_pr.get_authenticated_login(token)
        stored = {
            p.position: p
            for p in db.query(models.TaskPart)
            .filter(
                models.TaskPart.owner_id == owner_id,
                models.TaskPart.parent_key == parent,
            )
            .all()
        }
        for position, part in enumerate(parts):
            if position not in stored:
                stored[position] = models.TaskPart(
                    owner_id=owner_id, parent_key=parent, position=position,
                    repo=part.repo, title=part.title, body=part.body,
                    after_json=json.dumps(part.after),
                )
                db.add(stored[position])
        db.commit()

        for position, part in enumerate(parts):
            own = stored[position]
            if own.ticket_key:
                continue
            number = await github_pr.create_issue(
                token, own.repo, own.title,
                part_body(parent, part, position, len(parts)), me,
            )
            own.ticket_key = f"{own.repo}#{number}"
            # One at a time: an issue opened and not written down is opened twice.
            db.commit()

        _close(db, inquiry_id, "", "You")
