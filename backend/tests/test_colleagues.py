"""
Colleagues who ask in Slack about a work item.

Anyone in the workspace can ask, so what these pin is who is answered, which
work item is meant, what they are told, and what of their question is kept.
"""

import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models, schemas
from app.core import security
from app.core.database import Base, get_db
from app.services.pipeline import colleagues, task_board, task_record

ME = ["UME", "UAPP"]


def task(number: int, title: str, **kwargs) -> models.TrackedTask:
    return models.TrackedTask(
        ticket_key=f"acme/api#{number}", source="github", repo="acme/api", number=number,
        title=title, url=f"https://github.com/acme/api/issues/{number}", **kwargs,
    )


TASKS = [
    task(5, "Cap payment retries"),
    task(55, "Receipts in Hindi"),
    task(7, "Round payment totals"),
]
PULL = models.PRReview(repo="acme/api", pr_number=90, ticket_keys="acme/api#55")


def asked(text: str) -> colleagues.About:
    return colleagues.about(text, TASKS, [PULL])


@pytest.mark.parametrize("text,number", [
    ("is acme/api#5 done?", 5),
    ("status of api#55", 55),
    ("what about <https://github.com/acme/api/issues/5|this>", 5),
    ("is #55 deployed", 55),
    ("any update on ticket 7?", 7),
    ("is PR 90 merged?", 55),
    ("when will the payment retries be capped?", 5),
    ("is receipts in hindi live", 55),
])
def test_the_task_someone_means_is_found_however_they_name_it(text, number):
    assert asked(text) == colleagues.About("tasks", (f"acme/api#{number}",))


def test_several_and_everything_and_nothing():
    assert asked("status of #5 and #7?").keys == ("acme/api#5", "acme/api#7")
    assert asked("what are you working on?") == colleagues.EVERYTHING
    for text in ["I merged api#5", "is #555 done?", "web-api#5 done?",
                 "payment stuff done?", "lunch?", ""]:
        assert asked(text) == colleagues.NOTHING, text


def event(**changes) -> dict:
    return {"type": "message", "user": "U1", "channel": "C1", "ts": "1.1",
            "text": "<@UME> hi?", **changes}


def test_only_a_colleague_who_speaks_to_the_person_is_answered():
    assert colleagues.addressed(event(), ME)
    assert colleagues.addressed(event(text="hi", channel_type="im"), ME)
    for other in [
        {"text": "<@U9> hi?"},
        {"user": "UME"},
        {"bot_id": "B1"},
        {"subtype": "message_changed"},
        {"team": "T1", "user_team": "T2"},
    ]:
        assert colleagues.addressed(event(**other), ME) is None, other


def test_what_a_model_wrote_cannot_tag_anyone():
    card = schemas.TaskCard(
        key="acme/api#5", source="github", title="<!channel> & cards",
        url="https://github.com/acme/api/issues/5",
    )
    told = colleagues.facts(card)
    assert "&lt;!channel&gt; &amp; cards" in told
    assert "Status: Assigned, and not started" in told


# ---------------------------------------------------------------------------
# Answering, end to end, with Slack and the model stubbed
# ---------------------------------------------------------------------------

@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path}/c.db", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def account(db, owner_id: int, *, answers: int = 1) -> None:
    db.add(models.User(id=owner_id, email=f"{owner_id}@x.test", hashed_password="x"))
    db.add(models.Integration(
        owner_id=owner_id, service_name="slack",
        encrypted_credentials=security.encrypt_credentials(
            {"bot_token": f"xoxb-{owner_id}", "user_token": f"xoxp-{owner_id}"}
        ),
    ))
    db.add(models.PRAgentDefaults(owner_id=owner_id, answer_questions=answers))
    db.commit()


@pytest.fixture
def world(sessions, monkeypatch):
    """One account with one work item, and everything outside it recorded."""
    db = sessions()
    account(db, 1)
    db.add(task(5, "Cap <!channel> cards", owner_id=1))
    db.commit()

    seen = SimpleNamespace(db=db, sent=[], prompts=[], readers=[], model="Three <retries>.")
    colleagues._who.clear()

    async def ids(bot_token, user_token):
        return "UAPP", "UME"

    async def answer(bot_token, user_token, channel, text, thread_ts=None):
        seen.sent.append((channel, text, thread_ts))

    async def board(db, *, owner_id, integration_configs):
        return schemas.TaskBoard()

    def brief(db, *, owner_id, ticket_key, repo="", pr_number=0, reader):
        seen.readers.append(reader)
        return "## Requirement\nThree retries."

    class Model:
        async def ainvoke(self, prompt):
            seen.prompts.append(prompt)
            if isinstance(seen.model, Exception):
                raise seen.model
            return SimpleNamespace(content=seen.model)

    monkeypatch.setattr(colleagues.slack, "ids", ids)
    monkeypatch.setattr(colleagues.slack, "answer", answer)
    monkeypatch.setattr(task_board, "build", board)
    monkeypatch.setattr(task_record, "brief", brief)
    monkeypatch.setattr("app.services.chat.llm.get_llm", lambda **_: Model())
    yield seen
    db.close()


START = int(time.time())


def at(label: str) -> str:
    # A real time: a note from long ago is forgotten.
    return f"{START + float(label):.6f}"


def question(ts: str, text: str, private: bool = False, **extra) -> dict:
    return {
        "type": "message", "channel": "D1" if private else "C9",
        "channel_type": "im" if private else "channel", "user": "UBOSS",
        "ts": at(ts), "text": text, **extra,
    }


DELIVERED = [{"user_id": "UME"}]


async def test_a_colleague_is_told_what_github_would_tell_them(world):
    asked_ = question("1.1", "why is issue 5 not done yet? the secret one", private=True)

    assert await colleagues.on_message(world.db, asked_, DELIVERED) == {1}

    (channel, told, thread) = world.sent[0]
    assert (channel, thread) == ("D1", None)
    assert told.startswith("_Locus, answering for <@UME>_")
    assert "Status: " in told and "Three &lt;retries&gt;." in told
    assert "&lt;!channel&gt; cards" in told
    assert world.readers == [task_record.Reader.colleague]
    assert "Three retries." in world.prompts[0]

    # Slack delivers twice, and an answer is given once.
    assert await colleagues.on_message(world.db, asked_, DELIVERED) == set()
    assert len(world.sent) == 1

    # What they wrote in private goes into no record others can read.
    kept = world.db.query(models.CommunicationEvent).all()
    assert {(k.loop, k.pr_number, k.ticket_key) for k in kept} == {("asked", 0, "acme/api#5")}
    assert not any("the secret one" in (k.body or "") for k in kept)
    assert {k.participant for k in kept if k.direction == "received"} == {"A colleague"}
    assert any(k.direction == "sent" and k.target == "a direct message" for k in kept)

    note = world.db.query(models.InboxNote).one()
    assert (note.state, note.task_keys) == ("answered", "acme/api#5")


async def test_a_channel_is_answered_in_a_thread_and_only_when_tagged(world):
    await colleagues.on_message(world.db, question("2.1", "<@UME> status of api#5?"), [])
    assert world.sent[0][2] == at("2.1")

    for ts, text in [("3.1", "status of api#5?"), ("3.2", "<@UME> I closed api#5"),
                     ("3.3", "<@UME> lunch?")]:
        assert await colleagues.on_message(world.db, question(ts, text), []) == set(), text
    assert len(world.sent) == 1


async def test_the_facts_go_out_when_the_model_fails(world):
    world.model = RuntimeError("down")
    await colleagues.on_message(world.db, question("1.1", "<@UME> why is #5 open?"), [])
    assert "Status: " in world.sent[0][1]


async def test_nothing_is_answered_until_the_account_turns_it_on(world):
    world.db.query(models.PRAgentDefaults).update({"answer_questions": 0})
    world.db.commit()

    assert await colleagues.on_message(
        world.db, question("1.1", "status of #5?", private=True), DELIVERED
    ) == set()
    assert world.sent == []
    # Still kept for the person to answer.
    assert world.db.query(models.InboxNote).one().state == "waiting"


async def test_one_person_is_answered_only_so_often(world):
    for n in range(1, colleagues.AN_HOUR + 2):
        await colleagues.on_message(world.db, question(f"{n}.1", "<@UME> status of #5?"), [])
    assert len(world.sent) == colleagues.AN_HOUR


async def test_writing_there_oneself_settles_what_waited(world):
    await colleagues.on_message(world.db, question("1.1", "<@UME> lunch?"), [])
    await colleagues.on_message(
        world.db, question("1.2", "<@UME> noon?", private=True), DELIVERED
    )
    mine = question("1.3", "yes", user="UME")
    # Elsewhere in the channel says nothing about the thread that waits.
    await colleagues.on_message(world.db, mine, [])
    states = {n.ts: n.state for n in world.db.query(models.InboxNote).all()}
    assert states == {at("1.1"): "waiting", at("1.2"): "waiting"}

    await colleagues.on_message(world.db, {**mine, "thread_ts": at("1.1")}, [])
    await colleagues.on_message(world.db, question("1.4", "ok", private=True, user="UME"), [])
    states = {n.ts: n.state for n in world.db.query(models.InboxNote).all()}
    assert states == {at("1.1"): "done", at("1.2"): "done"}


async def test_an_app_shared_by_two_accounts_guesses_neither(world):
    account(world.db, 2)
    colleagues._who.clear()

    await colleagues.on_message(
        world.db, question("1.1", "status of #5?", private=True), [{"user_id": "UAPP"}]
    )
    assert world.db.query(models.InboxNote).count() == 0


# ---------------------------------------------------------------------------
# The Events API
# ---------------------------------------------------------------------------

def test_the_endpoint_answers_once_and_ignores_retries(world, sessions, monkeypatch):
    from app import main

    def override():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("SLACK_SIGNING_SECRET", "s3cret")
    main.app.dependency_overrides[get_db] = override

    def post(headers=None):
        body = json.dumps({"type": "event_callback",
                           "event": question("9.1", "<@UME> status of api#5?")}).encode()
        stamp = str(int(time.time()))
        signed = hmac.new(b"s3cret", b"v0:" + stamp.encode() + b":" + body, hashlib.sha256)
        return client.post("/webhooks/slack", content=body, headers={
            "X-Slack-Request-Timestamp": stamp,
            "X-Slack-Signature": "v0=" + signed.hexdigest(),
            **(headers or {}),
        })

    try:
        with TestClient(main.app) as client:
            assert post({"X-Slack-Retry-Num": "1"}).json()["ignored"] == "retry"
            assert world.sent == []
            assert post().status_code == 200
            assert post().status_code == 200
    finally:
        main.app.dependency_overrides.clear()
    assert len(world.sent) == 1
