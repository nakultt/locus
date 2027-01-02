"""
What was written to the person in Slack, also while nothing was listening.
"""

import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.core import security
from app.core.database import Base, get_db
from app.core.dependencies import get_current_user
from app.services.pipeline import colleagues, inbox


def test_slack_codes_are_shown_as_words():
    said = "<@U1|asha> see <https://x.dev/a|the run> in <#C1|pay>, <!channel> &lt;b&gt; 1 < 2"
    assert inbox.readable(said) == "@asha see the run in #pay, @channel <b> 1 < 2"
    assert inbox.readable("<https://x.dev>") == "https://x.dev"


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path}/i.db", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def account(db, owner_id: int, **credentials) -> None:
    db.add(models.User(id=owner_id, email=f"{owner_id}@x.test", hashed_password="x"))
    db.add(models.Integration(
        owner_id=owner_id, service_name="slack",
        encrypted_credentials=security.encrypt_credentials(credentials),
    ))
    db.commit()


@pytest.fixture
def world(sessions, monkeypatch):
    db = sessions()
    account(db, 1, bot_token="xoxb-1", user_token="xoxp-1")
    db.add(models.TrackedTask(
        owner_id=1, ticket_key="acme/api#5", source="github", repo="acme/api",
        number=5, title="Cap payment retries",
    ))
    db.commit()

    seen = SimpleNamespace(
        db=db, to_me=[], tagged=[], from_me=[], answered=[], broken=set()
    )
    colleagues._who.clear()

    async def ids(bot_token, user_token):
        return "UAPP", "UME"

    async def written(user_token, query, since):
        if user_token in seen.broken:
            raise RuntimeError("Slack refused the request: invalid_auth")
        if query == "to:me":
            return seen.to_me
        if query == "from:me":
            return seen.from_me
        return seen.tagged if query == "<@UME>" else []

    async def answer(db, owner_id, event):
        seen.answered.append(event)
        inbox.settle_note(db, owner_id, event["channel"], event["ts"], "answered", "told")

    monkeypatch.setattr(colleagues.slack, "ids", ids)
    monkeypatch.setattr(colleagues.slack, "written", written)
    monkeypatch.setattr(colleagues, "answer", answer)
    yield seen
    db.close()


START = time.time()


def hit(ago: float, channel: str, private: bool, who: str, text: str) -> dict:
    ts = f"{START - ago:.6f}"
    return {
        "channel": channel, "place": "pay", "ts": ts, "thread": None, "who": who,
        "name": who.lower(), "text": text, "link": f"https://slack/{channel}/{ts}",
        "private": private, "group": False,
    }


def states(db) -> dict[str, str]:
    db.expire_all()
    return {n.who: n.state for n in db.query(models.InboxNote).all()}


async def test_questions_asked_while_it_was_closed_are_answered_when_it_opens(world):
    # Before the first look there is nothing to catch up with, so what it finds is only listed.
    world.to_me = [hit(60, "D1", True, "UANA", "status of #5?")]
    assert await inbox.catch_up_once(world.db, 1) == 1
    assert states(world.db) == {"UANA": "waiting"}
    assert world.db.query(models.InboxNote).one().task_keys == "acme/api#5"
    assert world.answered == []

    world.to_me += [
        hit(50, "D2", True, "URAJ", "lunch?"),
        hit(40, "D3", True, "USAM", "is #5 done?"),
        # Too old to be a question any more.
        hit(100_000, "D4", True, "UOLD", "is #5 done?"),
    ]
    world.tagged = [hit(30, "C9", False, "UBOSS", "<@UME> status of api#5?")]
    # Answered by the person already.
    world.from_me = [hit(35, "D3", True, "UME", "yes, today")]

    assert await inbox.catch_up_once(world.db, 1) == 4
    assert await inbox.catch_up_once(world.db, 1) == 0
    # `answer` itself passes over what is not a question about a work item.
    assert [e["channel"] for e in world.answered] == ["D2", "C9"]
    assert states(world.db) == {
        "UBOSS": "answered", "USAM": "done", "URAJ": "answered",
        "UANA": "waiting", "UOLD": "waiting",
    }


async def test_a_look_that_broke_off_leaves_the_mark(world):
    await inbox.catch_up_once(world.db, 1)
    before = world.db.get(models.InboxMark, 1).heard_at
    world.broken.add("xoxp-1")

    with pytest.raises(RuntimeError):
        await inbox.catch_up_once(world.db, 1)
    world.db.expire_all()
    assert world.db.get(models.InboxMark, 1).heard_at == before
    health = world.db.query(models.IntegrationHealth).one()
    assert health.consecutive_failures == 1


async def test_old_messages_are_forgotten(world):
    world.db.add(models.InboxNote(
        owner_id=1, channel="D1", ts="1.0", who="U1", text="old",
        at=datetime.now(UTC) - timedelta(days=31),
    ))
    world.db.commit()
    await inbox.catch_up_once(world.db, 1)
    assert world.db.query(models.InboxNote).count() == 0


async def test_one_account_failing_does_not_stop_the_next(world, sessions, monkeypatch):
    account(world.db, 2, bot_token="xoxb-2", user_token="xoxp-2")
    world.broken.add("xoxp-1")
    world.to_me = [hit(60, "D1", True, "UANA", "hello?")]
    monkeypatch.setattr(inbox.database, "SessionLocal", sessions)

    assert await inbox.sweep_once() == 1
    assert [n.owner_id for n in world.db.query(models.InboxNote).all()] == [2]


def test_the_routes(world, sessions):
    from app import main

    account(world.db, 2, bot_token="xoxb-2")
    world.to_me = [hit(60, "D1", True, "UANA", "see <https://x.dev|this>")]
    current = {"id": 1}

    def override():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override
    main.app.dependency_overrides[get_current_user] = lambda: models.User(**current)
    try:
        with TestClient(main.app) as client:
            synced = client.post("/inbox/sync").json()
            assert synced["readable"] and synced["slack_connected"]
            [entry] = synced["entries"]
            assert (entry["who"], entry["text"]) == ("uana", "see this")
            assert entry["at"].endswith(("Z", "+00:00"))

            current["id"] = 2
            other = client.get("/inbox").json()
            assert other == {"entries": [], "readable": False, "slack_connected": True}
            gone = client.post(f"/inbox/{entry['id']}", json={"done": True})
            assert gone.status_code == 404

            current["id"] = 1
            done = client.post(f"/inbox/{entry['id']}", json={"done": True})
            assert done.status_code == 204
            assert client.get("/inbox").json()["entries"][0]["state"] == "done"

            world.broken.add("xoxp-1")
            failed = client.post("/inbox/sync")
            assert failed.status_code == 502 and "invalid_auth" in failed.json()["detail"]
    finally:
        main.app.dependency_overrides.clear()


async def test_where_the_app_is_not_the_answer_goes_out_as_the_person(monkeypatch):
    from app.services.integrations import slack

    used = []

    async def call(token, method, **kwargs):
        used.append(token)
        if token == "xoxb":
            raise RuntimeError("Slack refused the request: channel_not_found")
        return {}

    monkeypatch.setattr(slack, "_call", call)
    await slack.answer("xoxb", "xoxp", "D1", "hi")
    assert used == ["xoxb", "xoxp"]


async def test_a_search_keeps_what_people_wrote_since(monkeypatch):
    from app.services.integrations import slack

    def match(ts, **extra):
        link = f"https://slack/C1/p?thread_ts={START - 500:.6f}"
        return {"ts": f"{ts:.6f}", "channel": {"id": "C1"}, "permalink": link,
                "user": "U1", **extra}

    async def call(token, method, **kwargs):
        return {"messages": {"matches": [
            match(START), match(START, bot_id="B1"), match(START - 1000),
        ]}}

    monkeypatch.setattr(slack, "_call", call)
    [found] = await slack.written("xoxp", "to:me", START - 100)
    assert found["thread"] == f"{START - 500:.6f}"
