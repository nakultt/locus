"""
Looking after what the agent left open: its questions, the parts it split work
into, and pull requests whose checks fail or that conflict.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from app import models
from app.core.database import SessionLocal
from app.core.dependencies import get_integration_configs
from app.services.authoring import asking, errands, hands
from app.services.chat.llm import get_llm, message_text
from app.services.integrations import github_pr
from app.services.pipeline import task_progress
from app.services.pipeline.agent_settings import resolve_settings

logger = logging.getLogger(__name__)

# How often one pull request is repaired before a person is asked.
REPAIRS = 3
# After this, a repair that was asked for and changed nothing is the person's.
REPAIR_SECONDS = 15 * 60
# How much of a failing check the agent is given.
FAILURE = 8000

TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}

ANSWERED_PROMPT = """A developer asked questions about a task before writing it. Somebody wrote something afterwards.
Decide whether it answers the questions well enough to go on.

Questions:
---
{questions}
---

What was written:
---
{said}
---

"answered" is true when it gives a decision or the information asked for, also when it says to decide freely. It is false for "I will check", another question, or something unrelated.

Return ONLY JSON:
{{"answered": true|false}}"""


def _utc(stamp: datetime) -> datetime:
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


async def answers_it(questions: str, said: str) -> bool:
    """
    Whether what was written answers the question. No tools are bound: the text
    is anybody's who can comment.
    """
    prompt = ANSWERED_PROMPT.format(questions=questions, said=said[:4000])
    answer = message_text(await get_llm(temperature=0).ainvoke(prompt)).strip()
    answer = re.sub(r"^```[a-z]*\s*|\s*```$", "", answer)
    try:
        payload = json.loads(answer)
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("answered") is True


async def _comments(asked: models.AgentInquiry, token: str) -> list[tuple[str, str]]:
    issue = asking.issue_of(asked.ticket_key)
    if not issue or not token:
        return []
    said = []
    for comment in await github_pr.list_issue_comments(token, *issue):
        body = (comment.get("body") or "").strip()
        created = comment.get("created_at")
        # Anyone can comment on a public issue, and the answer goes to a program
        # with a shell. Locus's own comments are posted as the user, so they are
        # told apart by their marker.
        if (
            not body
            or "<!-- locus-" in body
            or comment.get("author_association") not in TRUSTED
            or not created
            or datetime.fromisoformat(created.replace("Z", "+00:00")) <= _utc(asked.at)
        ):
            continue
        said.append(((comment.get("user") or {}).get("login") or "someone", body))
    return said


async def thread_replies(config: dict, channel: str, ts: str) -> list[dict]:
    credentials = config.get("credentials") or {}
    token = credentials.get("bot_token") or config.get("api_key", "")
    if not token:
        return []
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            "https://slack.com/api/conversations.replies",
            headers={"Authorization": f"Bearer {token}"},
            params={"channel": channel, "ts": ts, "limit": 100},
        )
        payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Slack refused to read the thread: {payload.get('error')}")
    return payload.get("messages") or []


async def _look_for_answer(db: Session, asked: models.AgentInquiry, configs: dict) -> bool:
    said: list[tuple[str, str]] = []
    try:
        said += await _comments(asked, asking.github_token(configs))
    except Exception as exc:
        logger.warning("Could not read the comments about %s: %s", asked.ticket_key, exc)

    heard = ""
    if asked.slack_ts and "slack" in configs:
        try:
            replies = await thread_replies(
                configs["slack"], asked.slack_channel, asked.slack_ts
            )
        except Exception as exc:
            logger.warning("Could not read the thread about %s: %s", asked.ticket_key, exc)
            replies = []
        for reply in replies:
            ts, text = reply.get("ts"), (reply.get("text") or "").strip()
            own = reply.get("bot_id") or reply.get("subtype")
            if ts and text and not own and ts != asked.slack_ts:
                said.append((reply.get("user") or "someone", text))
                heard = ts
    if not said:
        return False

    # The same words were not enough a minute ago, and asking again costs a
    # model call.
    seen = f"{heard}/{len(said)}"
    if seen == asked.heard:
        return False
    everything = "\n\n".join(text for _, text in said)
    if not await answers_it(asked.body, everything):
        asked.heard = seen
        db.commit()
        return False
    return asking.settle(db, asked, everything, said[-1][0])


async def _close_split(db: Session, owner_id: int, configs: dict) -> int:
    """Close a parent issue once every part of it is finished."""
    token = asking.github_token(configs)
    progress = task_progress.Progress.load(db, owner_id)
    if not token or not progress.parts:
        return 0

    closed = 0
    for parent in dict.fromkeys(p.parent_key for p in progress.parts):
        issue = asking.issue_of(parent)
        own = [p for p in progress.parts if p.parent_key == parent]
        if (
            not issue
            or task_progress.is_finished(progress.statuses.get(parent.lower()))
            or not all(
                task_progress.part_finished(p, progress.statuses, progress.releases)
                for p in own
            )
        ):
            continue
        keys = ", ".join(p.ticket_key for p in own)
        why = f"<!-- locus-split -->\nEvery part is finished: {keys}. Closing."
        try:
            closed += bool(await github_pr.close_issue(token, *issue, why))
        except Exception as exc:
            logger.warning("Could not close %s: %s", parent, exc)
    return closed


def _machine_pulls(db: Session, owner_id: int) -> dict[tuple[str, int], str]:
    """The pull requests the agent opened, and the work item each is for."""
    rows = (
        db.query(models.AuthoringAttempt)
        .filter(
            models.AuthoringAttempt.owner_id == owner_id,
            models.AuthoringAttempt.opened == 1,
            models.AuthoringAttempt.pr_number.isnot(None),
        )
        .order_by(models.AuthoringAttempt.id)
        .all()
    )
    return {(row.repo, row.pr_number): row.ticket_key for row in rows if row.repo}


async def _repair(
    db: Session, owner_id: int, repo: str, number: int, key: str, token: str
) -> bool:
    pull = await github_pr.get_pull_request(token, repo, number)
    sha = (pull.get("head") or {}).get("sha") or ""
    if not sha or pull.get("state") != "open":
        return False

    known = db.query(models.PullTrouble).filter(
        models.PullTrouble.owner_id == owner_id,
        models.PullTrouble.repo == repo,
        models.PullTrouble.pr_number == number,
    ).first()

    if pull.get("mergeable") is False:
        kind = "conflict"
    else:
        state, _ = await github_pr.get_combined_ci_state(token, repo, sha)
        # Not finished says nothing yet, good or bad.
        if state == "pending":
            return False
        if state == "success":
            # GitHub works mergeability out lazily, and "not known" must not
            # forget how often a conflict has been tried.
            if known and not (known.kind == "conflict" and pull.get("mergeable") is None):
                db.delete(known)
                db.commit()
            return False
        kind = "checks"

    if known and known.sha == sha and known.kind == kind:
        waited = (datetime.now(UTC) - _utc(known.at)).total_seconds()
        if known.yours or waited <= REPAIR_SECONDS:
            return False
        # Asked, and the commit is still the one that failed. Unless it is at
        # it, nothing came of it.
        queued = db.query(models.AgentErrand.id).filter(
            models.AgentErrand.owner_id == owner_id,
            models.AgentErrand.ticket_key == key,
        ).first()
        if not hands.busy(owner_id, key) and not queued:
            known.yours, known.at = 1, datetime.now(UTC)
            db.commit()
        return False

    said = await github_pr.get_failures(token, repo, sha) if kind == "checks" else ""
    said = said[-FAILURE:]
    if known is None:
        known = models.PullTrouble(owner_id=owner_id, repo=repo, pr_number=number, tries=0)
        db.add(known)
    known.kind, known.sha = kind, sha
    known.tries = (known.tries or 0) + 1
    known.yours = int(known.tries > REPAIRS)
    known.detail = said[-1500:] or None
    known.at = datetime.now(UTC)
    yours = bool(known.yours)
    db.commit()

    if not yours:
        errands.queue(
            db, owner_id=owner_id, ticket_key=key, kind=kind,
            repo=repo, pr_number=number, said=said or None,
        )
    return not yours


async def _repair_all(db: Session, owner_id: int, configs: dict) -> int:
    token = asking.github_token(configs)
    if not token:
        return 0
    asked = 0
    for (repo, number), key in _machine_pulls(db, owner_id).items():
        try:
            review = db.query(models.PRReview).filter(
                models.PRReview.owner_id == owner_id,
                models.PRReview.repo == repo,
                models.PRReview.pr_number == number,
            ).first()
            # While a reviewer waits for changes, the push that brings them is
            # checked anew.
            if review and review.state in ("merged", "closed", "changes_requested"):
                continue
            registration = asking.registration_for(db, owner_id, repo)
            settings = resolve_settings(db, owner_id, registration, ticket_key=key)
            if (
                settings.authoring_mode != "autonomous"
                or settings.handed_back
                or not settings.auto_start_on_checks
            ):
                continue
            asked += await _repair(db, owner_id, repo, number, key, token)
        except Exception as exc:
            db.rollback()
            logger.warning("Could not look at the checks of %s#%s: %s", repo, number, exc)
    return asked


def _owners(db: Session) -> list[int]:
    asked = db.query(models.AgentInquiry.owner_id).filter(
        models.AgentInquiry.answered_at.is_(None)
    )
    parts = db.query(models.TaskPart.owner_id)
    pulls = db.query(models.AuthoringAttempt.owner_id).filter(
        models.AuthoringAttempt.opened == 1
    )
    return sorted({row.owner_id for query in (asked, parts, pulls) for row in query.distinct()})


async def sweep_once() -> int:
    """One look for every account. Returns how many things moved."""
    db = SessionLocal()
    moved = 0
    try:
        for owner_id in _owners(db):
            try:
                configs = get_integration_configs(db, owner_id)
                waiting = db.query(models.AgentInquiry).filter(
                    models.AgentInquiry.owner_id == owner_id,
                    models.AgentInquiry.answered_at.is_(None),
                ).all()
                for asked in [a for a in waiting if not asking.parts_of(a)]:
                    try:
                        moved += await _look_for_answer(db, asked, configs)
                    except Exception as exc:
                        db.rollback()
                        logger.warning("Could not look for an answer: %s", exc)
                moved += await _close_split(db, owner_id, configs)
                moved += await _repair_all(db, owner_id, configs)
            except Exception:
                # One account's dead token must not cost the accounts after it.
                db.rollback()
                logger.exception("Agent upkeep failed for user %s", owner_id)
    finally:
        db.close()
    return moved
