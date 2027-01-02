"""
Slack messages written to the person, or tagging them, also while nothing was
listening.

Shown to that person only: none of it goes into a work item's record, a brief
or a report.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.core import database
from app.core.dependencies import get_integration_configs
from app.services import integration_health
from app.services.integrations import slack

logger = logging.getLogger(__name__)

# Older ones are forgotten.
KEPT = timedelta(days=30)
# The very first look goes this far back, and answers nothing it finds.
FIRST = timedelta(hours=24)
# A question this old has been answered some other way, or is no longer one.
ANSWER_WITHIN = timedelta(hours=24)
# Slack takes a little while to let a search find a message.
OVERLAP = timedelta(minutes=10)
SHOWN = 200


def _utc(stamp: datetime) -> datetime:
    # SQLite gives back UTC without saying so.
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def _seconds(ts: str) -> float:
    try:
        return float(ts)
    except (TypeError, ValueError):
        return 0.0


def readable(text: str) -> str:
    """Slack's own codes for links, people and channels, as someone reads them."""
    out: list[str] = []
    rest = text
    while "<" in rest:
        before, after = rest.split("<", 1)
        out.append(before)
        if ">" not in after:
            out.append("<")
            rest = after
            break
        code, rest = after.split(">", 1)
        target, bar, name = code.partition("|")
        if bar and target[:1] in ("@", "#"):
            out.append(target[0] + name)
        elif target[:1] == "!":
            out.append("@" + (name if bar else target[1:]).lstrip("@"))
        else:
            out.append(name if bar else target)
    out.append(rest)
    return "".join(out).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


# ---------------------------------------------------------------------------
# What is kept
# ---------------------------------------------------------------------------

def _notes(db: Session, owner_id: int):
    return db.query(models.InboxNote).filter(models.InboxNote.owner_id == owner_id)


def _forget(db: Session, owner_id: int) -> None:
    _notes(db, owner_id).filter(
        models.InboxNote.at < datetime.now(UTC) - KEPT
    ).delete(synchronize_session=False)
    db.commit()


def take_note(
    db: Session,
    owner_id: int,
    *,
    channel: str,
    ts: str,
    thread: str | None,
    who: str,
    text: str,
    private: bool,
    keys: list[str],
    place: str | None = None,
    name: str | None = None,
    link: str | None = None,
    state: str = "waiting",
) -> bool:
    """Keep a message. False when it is there already: an event and a search both find it."""
    _forget(db, owner_id)
    db.add(models.InboxNote(
        owner_id=owner_id, channel=channel, ts=ts, thread_ts=thread, who=who,
        text=text, private=int(private), task_keys="\n".join(keys), place=place,
        name=name, link=link, state=state,
        at=datetime.fromtimestamp(_seconds(ts), UTC),
    ))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
    # A search knows names and links that the event did not carry.
    row = _notes(db, owner_id).filter(
        models.InboxNote.channel == channel, models.InboxNote.ts == ts
    ).first()
    if row:
        row.place, row.name, row.link = (
            row.place or place, row.name or name, row.link or link
        )
        db.commit()
    return False


def settle_note(
    db: Session, owner_id: int, channel: str, ts: str, state: str, told: str | None = None
) -> None:
    changes: dict = {"state": state}
    if told is not None:
        changes["told"] = told
    _notes(db, owner_id).filter(
        models.InboxNote.channel == channel, models.InboxNote.ts == ts
    ).update(changes, synchronize_session=False)
    db.commit()


def settle_place(db: Session, owner_id: int, channel: str, thread: str | None) -> None:
    """The person wrote in the same conversation or thread, so what waited there is done."""
    there = [models.InboxNote.private == 1]
    # Compared with None, these would match every message outside a thread.
    if thread:
        there += [models.InboxNote.thread_ts == thread, models.InboxNote.ts == thread]
    _notes(db, owner_id).filter(
        models.InboxNote.channel == channel,
        models.InboxNote.state == "waiting",
        or_(*there),
    ).update({"state": "done"}, synchronize_session=False)
    db.commit()


def finish(db: Session, owner_id: int, note_id: int, done: bool) -> bool:
    """False when the account has no such message."""
    row = _notes(db, owner_id).filter(models.InboxNote.id == note_id).first()
    if row is None:
        return False
    row.state = "done" if done else "waiting"
    db.commit()
    return True


def view(db: Session, owner_id: int) -> schemas.Inbox:
    from app.services.pipeline import colleagues

    config = get_integration_configs(db, owner_id).get("slack") or {}
    bot_token, user_token = colleagues.tokens(config)
    rows = (
        _notes(db, owner_id)
        .order_by(models.InboxNote.at.desc(), models.InboxNote.id.desc())
        .limit(SHOWN)
        .all()
    )
    return schemas.Inbox(
        readable=bool(user_token),
        slack_connected=bool(bot_token),
        entries=[
            schemas.InboxEntry(
                id=r.id, who=r.name or r.who, place=r.place, private=bool(r.private),
                text=readable(r.text), link=r.link, state=r.state,
                task_keys=(r.task_keys or "").split(),
                told=readable(r.told) if r.told else None, at=_utc(r.at),
            )
            for r in rows
        ],
    )


# ---------------------------------------------------------------------------
# Catching up
# ---------------------------------------------------------------------------

def _already_replied(hit: dict, mine: list[dict]) -> bool:
    """Whether the person has said something after this, where it was asked."""
    def place(h: dict) -> str:
        return h["thread"] or h["ts"]

    return any(
        m["channel"] == hit["channel"]
        and _seconds(m["ts"]) > _seconds(hit["ts"])
        # In private, whatever they wrote next. In a channel, only the same thread.
        and (hit["private"] or place(m) == place(hit))
        for m in mine
    )


def _as_event(hit: dict) -> dict:
    """A search hit in the shape a live message has."""
    kind = "im" if hit["private"] else "mpim" if hit["group"] else "channel"
    event = {
        "type": "message", "channel": hit["channel"], "user": hit["who"],
        "ts": hit["ts"], "text": hit["text"], "channel_type": kind,
    }
    for name, value in (("thread_ts", hit["thread"]), ("team", hit.get("team")),
                        ("user_team", hit.get("user_team"))):
        if value:
            event[name] = value
    return event


async def catch_up_once(db: Session, owner_id: int) -> int:
    """
    Take in what was written to the person since the last look, and answer the
    questions about work items. Returns how many messages are new.

    A Slack failure raises and leaves the mark where it was, so a look that
    broke off is made again from the same place.
    """
    from app.services.pipeline import colleagues

    config = get_integration_configs(db, owner_id).get("slack") or {}
    _, user_token = colleagues.tokens(config)
    if not user_token:
        return 0
    _forget(db, owner_id)
    started = datetime.now(UTC)
    mark = db.get(models.InboxMark, owner_id)
    since = ((_utc(mark.heard_at) if mark else started - FIRST) - OVERLAP).timestamp()

    try:
        app, person = await colleagues.who(db, owner_id, config)
        found: list[tuple[bool, dict]] = []
        if person:
            hits = [
                h for h in await slack.written(user_token, "to:me", since) if h["private"]
            ]
            for tagged in filter(None, (person, app)):
                hits += [
                    h for h in await slack.written(user_token, f"<@{tagged}>", since)
                    if f"<@{tagged}" in h["text"]
                ]
            mine = [
                m for m in await slack.written(user_token, "from:me", since)
                if colleagues.MARKER not in m["text"].lower()
            ]
            found = [
                (_already_replied(h, mine), h) for h in hits
                if h["who"] and h["who"] not in (person, app)
            ]
    except Exception as e:
        integration_health.record_failure(
            db, owner_id=owner_id, service="slack", error=str(e) or type(e).__name__
        )
        raise
    integration_health.record_success(db, owner_id=owner_id, service="slack")

    new = 0
    # Oldest first, so that answers go out in the order the questions came.
    for replied, hit in sorted(found, key=lambda pair: _seconds(pair[1]["ts"])):
        added = take_note(
            db, owner_id,
            channel=hit["channel"], ts=hit["ts"], thread=hit["thread"], who=hit["who"],
            text=hit["text"], private=hit["private"], place=hit["place"],
            name=hit["name"], link=hit["link"],
            keys=colleagues.about_tasks(db, owner_id, hit["text"]),
            state="done" if replied else "waiting",
        )
        if not added:
            if replied:
                settle_place(db, owner_id, hit["channel"], hit["thread"] or hit["ts"])
            continue
        new += 1
        recent = started.timestamp() - _seconds(hit["ts"]) < ANSWER_WITHIN.total_seconds()
        if mark and not replied and recent:
            try:
                await colleagues.answer(db, owner_id, _as_event(hit))
            except Exception as e:
                db.rollback()
                logger.warning("A question in Slack was not answered: %s", e)

    mark = db.get(models.InboxMark, owner_id)
    if mark:
        mark.heard_at = started
    else:
        db.add(models.InboxMark(owner_id=owner_id, heard_at=started))
    db.commit()
    return new


async def sweep_once() -> int:
    """Catch up every account that gave its own Slack token."""
    db = database.SessionLocal()
    try:
        owners = [
            owner for (owner,) in db.query(models.Integration.owner_id)
            .filter(models.Integration.service_name == "slack")
            .order_by(models.Integration.owner_id)
        ]
        new = 0
        for owner in owners:
            try:
                new += await catch_up_once(db, owner)
            except Exception as e:
                # One account's broken token must not stop the rest.
                db.rollback()
                logger.warning("Could not catch up Slack for account %s: %s", owner, e)
        return new
    finally:
        db.close()
