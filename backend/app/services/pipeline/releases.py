"""
Getting a tested change into production: asking the DevOps team, hearing what
they say, and checking with GitHub that production holds the change. Locus
starts no deployment itself.

Deployments are polled rather than received: GitHub's webhook here carries pull
requests, and what somebody answered in a Slack thread has to be asked for
anyway.

The reply classifier runs on a bare model with no tools bound. Whoever can post
in the thread writes what it reads.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.core.database import SessionLocal
from app.core.dependencies import get_integration_configs
from app.services import integration_health
from app.services.authoring import errands
from app.services.chat.llm import get_llm, message_text
from app.services.integrations import github_deploys, github_pr
from app.services.pipeline import comms_log, merge_actions, report_sync, review_flow
from app.services.pipeline.agent_settings import (
    EffectiveSettings,
    deploys_to,
    resolve_settings,
)
from app.services.pipeline.task_progress import newest_releases

logger = logging.getLogger(__name__)

# Staging usually fills itself. Somebody is asked only when it has not by then.
STAGING_PATIENCE = timedelta(minutes=20)
# Nobody is asked about a change that has been waiting this long: going live
# must not announce the past.
ASK_WITHIN = timedelta(days=3)
# How long one is followed while it is not live.
FOLLOW = timedelta(days=60)
# How long after it went live a step back in production is still noticed.
GUARD = timedelta(days=7)
# The newest deployments read before giving up on finding what is running.
NEWEST = 6

PROMPT = """Someone on a DevOps team replied to a request to deploy one change to production.
Decide what the reply says.

Reply:
---
{reply}
---

Answer with one verdict:
- "deployed": it says the change IS in production now
- "failed": it says a deployment was tried and did not work
- "blocked": it says it cannot be deployed yet, and something has to happen first
- "other": anything else, such as a question, "on it", "will do later", or anything you \
are unsure about

A wrong "deployed" tells everyone a change is live when it is not. When unsure, answer "other".

Return ONLY JSON:
{{"verdict": "deployed|failed|blocked|other"}}"""

SAID = {"deployed": "live", "failed": "failed", "blocked": "blocked"}

DATABASE = ("migration", "migrate/", ".sql", "schema.prisma", "alembic")
SETTINGS = (
    "dockerfile", "docker-compose", ".env", "terraform", ".tf", "helm", "k8s",
    "kubernetes", "config/", "settings.", "package.json", "requirements",
    "pyproject.toml", "cargo.toml", "go.mod", ".github/workflows", "vercel.json",
)


def _utc(stamp: datetime) -> datetime:
    """SQLite stores UTC without saying so."""
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def _token(configs: dict) -> str:
    return (configs.get("github") or {}).get("api_key") or ""


def _describe(error: BaseException) -> str:
    return str(error) or error.__class__.__name__


def _health(db: Session, owner_id: int, service: str, error: BaseException | None = None):
    if error is None:
        integration_health.record_success(db, owner_id=owner_id, service=service)
    else:
        integration_health.record_failure(
            db, owner_id=owner_id, service=service, error=_describe(error)
        )


def _record(db: Session, release: models.Release, **event) -> None:
    # The column is short, and an error too long for it would cost the row.
    event["outcome"] = (event.get("outcome") or "")[:32] or None
    comms_log.record(
        db, owner_id=release.owner_id, repo=release.repo,
        pr_number=release.pr_number, ticket_key=release.ticket_key,
        loop="deploy", **event,
    )


def _find(
    db: Session, owner_id: int, repo: str, pr_number: int, step: str
) -> models.Release | None:
    return (
        db.query(models.Release)
        .filter(
            models.Release.owner_id == owner_id,
            func.lower(models.Release.repo) == repo.lower(),
            models.Release.pr_number == pr_number,
            models.Release.step == step,
        )
        .first()
    )


def _claim(db: Session, release: models.Release, column, empty, value) -> bool:
    """Set `column` if nobody has, so that a merge and a sweep cannot both send."""
    won = (
        db.query(models.Release)
        .filter(models.Release.id == release.id, column == empty)
        .update({column: value}, synchronize_session=False)
    )
    db.commit()
    db.refresh(release)
    return bool(won)


def _move(
    db: Session, release: models.Release, state: str, *, verified: bool,
    who: str, detail: str, link: str | None = None,
) -> None:
    release.state = state
    release.verified = int(verified)
    release.who = who
    release.detail = detail
    release.link = link
    release.changed_at = datetime.now(UTC)
    db.commit()


# ---- Slack

async def _slack(config: dict, method: str, *, params=None, body=None) -> dict:
    credentials = config.get("credentials") or {}
    token = credentials.get("bot_token") or config.get("api_key")
    if not token:
        raise RuntimeError("Slack has no bot token")
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.request(
            "POST" if body is not None else "GET",
            f"https://slack.com/api/{method}",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            json=body,
        )
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(payload.get("error") or "Slack refused")
    return payload


async def _slack_post(
    config: dict, channel: str, text: str, thread_ts: str | None = None
) -> tuple[str, str]:
    """Post, and say where it landed: replies are read by channel id and ts."""
    body = {"channel": channel, "text": text}
    if thread_ts:
        body["thread_ts"] = thread_ts
    payload = await _slack(config, "chat.postMessage", body=body)
    return payload.get("channel") or channel, payload.get("ts") or ""


async def _slack_replies(config: dict, channel: str, thread: str, since: str) -> list[dict]:
    replies: list[dict] = []
    cursor = ""
    while True:
        page = await _slack(config, "conversations.replies", params={
            "channel": channel, "ts": thread, "oldest": since,
            "limit": 200, "cursor": cursor,
        })
        replies.extend(page.get("messages") or [])
        cursor = (page.get("response_metadata") or {}).get("next_cursor") or ""
        if not cursor:
            return replies


def later(ts: str, than: str) -> bool:
    """Slack's times are seconds with a counter behind the point, and compare as such."""
    def parts(value: str) -> tuple[int, int]:
        seconds, _, rest = (value or "").partition(".")
        return (
            int(seconds) if seconds.isdigit() else 0,
            int(rest) if rest.isdigit() else 0,
        )

    return parts(ts) > parts(than)


# ---- asking

def worth_a_look(paths: list[str]) -> tuple[list[str], list[str]]:
    """Files someone deploying has to know about."""
    def has(path: str, words: tuple[str, ...]) -> bool:
        return any(word in path.lower() for word in words)

    database = [p for p in paths if has(p, DATABASE)]
    return database, [p for p in paths if p not in database and has(p, SETTINGS)]


def _request(
    release: models.Release, people: list[str], paths: list[str] | None
) -> str:
    short = release.sha[:7]
    who = "".join(f"@{p.lstrip('@')} " for p in people)
    if release.step == "staging":
        tested = "The testers are asked once it is there."
    elif release.tested:
        tested = "*Tested:* the testers signed it off."
    else:
        tested = "*Tested:* no tester was asked."
    lines = [
        f":ship: {who}*Ready for {release.environment}* - "
        f"<{release.url}|{release.repo}#{release.pr_number}>",
        release.title,
        "",
        tested,
    ]
    if short:
        lines.append(f"*Commit:* `{short}`")

    def named(files: list[str]) -> str:
        return ", ".join(f"`{f}`" for f in files[:5])

    if paths is None:
        # Silence here would read as nothing to look out for.
        lines.append(
            "*The changed files could not be listed, so check for database "
            "changes yourself.*"
        )
    else:
        database, settings = worth_a_look(paths)
        if database:
            lines.append(f"*Changes the database:* {named(database)}")
        if settings:
            lines.append(f"*Changes settings or dependencies:* {named(settings)}")
        if not database and not settings:
            lines.append("No database, settings or dependency files were changed.")
    if short:
        lines.append(f"*To go back:* revert `{short}`, or deploy the version before it.")
    lines += ["", "_Reply in this thread: deployed, failed or blocked, and why._"]
    return "\n".join(lines)


async def _ask_devops(
    db: Session, release: models.Release, settings: EffectiveSettings, configs: dict
) -> None:
    channel = settings.devops_slack_channel
    # Said to have been asked whether or not it arrives: a channel that does
    # not exist is reported once, not every minute.
    if not channel or not _claim(
        db, release, models.Release.asked_at, None, datetime.now(UTC)
    ):
        return

    try:
        paths = await github_deploys.changed_paths(
            _token(configs), release.repo, release.pr_number
        )
    except Exception as e:
        logger.warning("Could not list files of %s#%s: %s", release.repo, release.pr_number, e)
        paths = None

    text = _request(release, settings.devops_contacts, paths)
    failed = None
    try:
        where, ts = await _slack_post(configs.get("slack") or {}, channel, text)
        release.slack_channel, release.slack_ts, release.slack_last_ts = where, ts, ts
        db.commit()
    except Exception as e:
        failed = e
    _health(db, release.owner_id, "slack", failed)
    _record(
        db, release, direction="sent", channel="slack", target=channel,
        participant=", ".join(settings.devops_contacts) or None, body=text,
        outcome=_describe(failed) if failed else "ready_to_deploy",
        succeeded=failed is None,
    )


async def hand_over(
    db: Session,
    *,
    owner_id: int,
    settings: EffectiveSettings,
    configs: dict,
    step: str,
    repo: str,
    pr_number: int,
    ticket_key: str | None,
    tested: bool,
) -> None:
    """
    A change is ready for its next place: staging or production.

    Does nothing for a repository that has no such place, and nothing the
    second time for the same pull request and step.
    """
    environment = (
        settings.staging_environment if step == "staging" else deploys_to(settings)
    )
    if not environment or _find(db, owner_id, repo, pr_number, step):
        return

    pull = await github_pr.get_pull_request(_token(configs), repo, pr_number)
    title = (
        db.query(models.PRReview.pr_title)
        .filter(
            models.PRReview.owner_id == owner_id,
            func.lower(models.PRReview.repo) == repo.lower(),
            models.PRReview.pr_number == pr_number,
        )
        .scalar()
    )
    now = datetime.now(UTC)
    release = models.Release(
        owner_id=owner_id, ticket_key=ticket_key, repo=repo, pr_number=pr_number,
        title=title or pull.get("title") or "", url=pull.get("html_url") or "",
        sha=pull.get("merge_commit_sha") or "", environment=environment,
        step=step, state="waiting", tested=int(tested), at=now, changed_at=now,
    )
    db.add(release)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return

    if step == "production":
        await _ask_devops(db, release, settings, configs)


# ---- what GitHub shows

async def look(
    token: str, repo: str, environment: str, sha: str
) -> tuple[str, str | None]:
    """
    Read the newest deployments, newest first, until one says what is running.

    Returns (seen, link): nothing, live, failed, or without -- something
    without the change is running.
    """
    for deployment in (await github_deploys.deployments(token, repo, environment))[:NEWEST]:
        number, deployed = deployment.get("id"), deployment.get("sha")
        if number is None or not deployed:
            continue
        status = await github_deploys.deployment_status(token, repo, number)
        link = next(
            (status[k] for k in ("log_url", "target_url", "environment_url") if status.get(k)),
            None,
        )
        state = status.get("state")
        if state == "success":
            holds = await github_deploys.contains(token, repo, sha, deployed)
            return ("live" if holds else "without"), link
        # An older one failing says nothing about this change.
        if state in ("failure", "error") and await github_deploys.contains(
            token, repo, sha, deployed
        ):
            return "failed", link
    return "nothing", None


def judge(
    release: models.Release, seen: tuple[str, str | None]
) -> tuple[str, str | None] | None:
    """What a look changes, or None."""
    kind, link = seen
    if kind == "live" and (release.state != "live" or not release.verified):
        return "live", link
    if kind == "failed" and release.state in ("waiting", "blocked"):
        return "failed", link
    # Until GitHub has shown it there, an older version running is simply the
    # one before.
    if kind == "without" and release.state == "live" and release.verified:
        return "rolled_back", link
    return None


# ---- following

async def _classify(reply: str) -> str:
    """Raises when no model answered, which is not the same as "other"."""
    response = await get_llm(temperature=0).ainvoke(PROMPT.format(reply=reply[:2000]))
    text = message_text(response).strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        verdict = str(json.loads(text).get("verdict") or "").lower()
    except (ValueError, AttributeError):
        return "other"
    return verdict if verdict in SAID else "other"


async def _have_it_fixed(
    db: Session, release: models.Release, configs: dict, words: str, link: str | None
) -> None:
    """
    Leave the coding agent what is known about a failed deployment. Whether it
    may act is its own decision.
    """
    if not release.ticket_key:
        return
    log = ""
    if link:
        try:
            log = await github_deploys.run_failures(_token(configs), release.repo, link)
        except Exception as e:
            # Said, or the agent would take the silence for an empty log.
            log = f"(the log could not be read: {_describe(e)})"
    said = f"Deploying to {release.environment} failed: {words}"
    said += f"\n{link}" if link else ""
    errands.queue(
        db, owner_id=release.owner_id, ticket_key=release.ticket_key, kind="deploy",
        repo=release.repo, pr_number=release.pr_number, said=f"{said}\n{log}".strip(),
    )


async def _tell_devops(
    db: Session, release: models.Release, configs: dict, words: str, link: str | None
) -> None:
    """Say in the thread what GitHub showed, so that nobody has to ask."""
    if not release.slack_ts:
        return
    mark = ":white_check_mark:" if release.state == "live" else ":rotating_light:"
    text = (
        f"{mark} *{release.repo}#{release.pr_number}*: GitHub shows that "
        f"{words[:1].lower()}{words[1:]}" + (f" <{link}|See it>" if link else "")
    )
    failed = None
    try:
        await _slack_post(
            configs.get("slack") or {}, release.slack_channel, text, release.slack_ts
        )
    except Exception as e:
        failed = e
    _health(db, release.owner_id, "slack", failed)
    _record(
        db, release, direction="sent", channel="slack", target=release.slack_channel,
        body=text, outcome=_describe(failed) if failed else release.state,
        succeeded=failed is None,
    )


async def _hear_devops(db: Session, release: models.Release, configs: dict) -> bool:
    """Read what was answered in the thread. True when it moved the release."""
    if not release.slack_ts or (release.state == "live" and release.verified):
        return False
    try:
        replies = await _slack_replies(
            configs.get("slack") or {}, release.slack_channel,
            release.slack_ts, release.slack_last_ts or release.slack_ts,
        )
    except Exception as e:
        _health(db, release.owner_id, "slack", e)
        raise
    _health(db, release.owner_id, "slack")

    moved = False
    for reply in replies:
        ts, said = reply.get("ts"), reply.get("text") or ""
        if (
            reply.get("bot_id") or reply.get("subtype") or not ts
            or ts == release.slack_ts or not said.strip()
            or not later(ts, release.slack_last_ts or release.slack_ts)
        ):
            continue
        # Not judged, it is read again next time rather than passed over.
        verdict = await _classify(said)
        who = reply.get("user") or "someone"
        _record(
            db, release, direction="received", channel="slack", participant=who,
            target=release.slack_channel, body=said, outcome=verdict,
        )
        release.slack_last_ts = ts
        db.commit()
        if state := SAID.get(verdict):
            _move(db, release, state, verified=False, who=who, detail=said)
            if state == "failed":
                await _have_it_fixed(db, release, configs, said, None)
            moved = True
    return moved


async def _follow(db: Session, release: models.Release, configs: dict) -> bool:
    heard, unheard = False, None
    try:
        heard = await _hear_devops(db, release, configs)
    except Exception as e:
        # GitHub is still looked at; a Slack outage hides no deployment.
        unheard = e

    seen = ("nothing", None)
    if release.sha:
        try:
            seen = await look(
                _token(configs), release.repo, release.environment, release.sha
            )
        except Exception as e:
            _health(db, release.owner_id, "github", e)
            raise
        _health(db, release.owner_id, "github")

    change = judge(release, seen)
    if change:
        state, link = change
        words = {
            "live": f"{release.environment} holds this change.",
            "rolled_back": f"{release.environment} runs a version without this change.",
        }.get(state, "The deployment failed.")
        _move(
            db, release, state, verified=state == "live", who="GitHub",
            detail=words, link=link,
        )
        _record(
            db, release, direction="received", channel="github", participant="GitHub",
            body=words, outcome=state, permalink=link,
        )
        await _tell_devops(db, release, configs, words, link)
        if state == "failed":
            await _have_it_fixed(db, release, configs, words, link)
    if unheard:
        raise unheard
    return heard or bool(change)


async def _tell_testers(
    db: Session, release: models.Release, settings: EffectiveSettings, configs: dict
) -> None:
    """
    Staging has the change, so now it can be tested. The same request a merge
    sends without staging.
    """
    owner_id, repo, number = release.owner_id, release.repo, release.pr_number
    result: schemas.PRAnalysisResult | None = None
    if settings.slack_channel or settings.qa_emails:
        result = report_sync._last_analysis(
            db, owner_id=owner_id, repo=repo, pr_number=number
        )
    if result is None:
        # Nobody to test it, so it goes straight on.
        await hand_over(
            db, owner_id=owner_id, settings=settings, configs=configs,
            step="production", repo=repo, pr_number=number,
            ticket_key=release.ticket_key, tested=False,
        )
        _claim(db, release, models.Release.told, 0, 1)
        return

    asks = review_flow.asks_for_qa(db, owner_id=owner_id, repo=repo, pr_number=number)
    if not _claim(db, release, models.Release.told, 0, 1):
        return
    outcome = schemas.MergeActionResult()
    await merge_actions.ask_testers(
        result, configs, outcome,
        qa_recipients=settings.qa_emails,
        qa_slack_channel=settings.slack_channel,
        review_asks=asks, db=db, user_id=owner_id,
    )
    for failed in outcome.errors:
        logger.warning("Asking the testers about %s#%s: %s", repo, number, failed)
    merge_actions.record_testers(
        db, owner_id, result, settings, outcome, ticket_key=release.ticket_key
    )


async def signed_off(
    db: Session,
    *,
    owner_id: int,
    repo: str,
    pr_number: int,
    ticket_key: str | None,
    configs: dict,
) -> None:
    """A tester passed it, so it goes to production, if this repository has one."""
    registration = db.query(models.RepoWebhook).filter(
        func.lower(models.RepoWebhook.repo) == repo.lower(),
        models.RepoWebhook.owner_id == owner_id,
    ).first()
    await hand_over(
        db, owner_id=owner_id,
        settings=resolve_settings(db, owner_id, registration, ticket_key=ticket_key),
        configs=configs, step="production", repo=repo, pr_number=pr_number,
        ticket_key=ticket_key, tested=True,
    )


async def follow_owner(db: Session, owner_id: int) -> int:
    """One look at every change of one account. Returns how many moved."""
    releases = newest_releases(db, owner_id)
    if not releases:
        return 0
    configs = get_integration_configs(db, owner_id)
    moved, now = 0, datetime.now(UTC)
    for release in releases:
        name = f"{release.repo}#{release.pr_number}"
        try:
            live = release.state == "live"
            # Nothing is asked of GitHub about a staging that has the change.
            if release.step == "staging" and live and release.told:
                continue
            if not (release.step == "staging" and live) and (
                now - _utc(release.changed_at) > (GUARD if live else FOLLOW)
            ):
                continue
            registration = db.query(models.RepoWebhook).filter(
                func.lower(models.RepoWebhook.repo) == release.repo.lower(),
                models.RepoWebhook.owner_id == owner_id,
            ).first()
            settings = resolve_settings(
                db, owner_id, registration, ticket_key=release.ticket_key
            )
            if release.step == "staging" and live:
                await _tell_testers(db, release, settings, configs)
                moved += 1
                continue
            patience = STAGING_PATIENCE if release.step == "staging" else timedelta()
            if (
                release.asked_at is None and not live
                and patience <= now - _utc(release.at) < ASK_WITHIN
            ):
                await _ask_devops(db, release, settings, configs)
            moved += await _follow(db, release, configs)
        except Exception as e:
            # One that cannot be read must not hold up the others.
            db.rollback()
            logger.warning("Could not follow %s: %s", name, e)
    return moved


async def sweep_once() -> int:
    db = SessionLocal()
    try:
        owners = [row[0] for row in db.query(models.Release.owner_id).distinct()]
        moved = 0
        for owner_id in owners:
            try:
                moved += await follow_owner(db, owner_id)
            except Exception:
                db.rollback()
                logger.exception("Following releases failed for user %s", owner_id)
        return moved
    finally:
        db.close()
