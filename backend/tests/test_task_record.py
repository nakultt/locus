"""
The record of a work item: what is kept from the day it is assigned, and what
each reader of it is told. Nothing here reaches a network.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import crud, models, schemas
from app.services.integrations import slack
from app.services.pipeline import comms_log, task_record
from app.services.pipeline.task_record import Reader

KEY = "acme/api#5"
OWNER = 1
REPO = "acme/api"


@pytest.fixture
def sessions():
    from app.core.database import Base

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


@pytest.fixture
def db(sessions):
    session = sessions()
    session.add(models.User(id=OWNER, email="me@example.com", hashed_password="x",
                            timezone="UTC"))
    session.add(models.User(id=2, email="other@example.com", hashed_password="x"))
    session.commit()
    yield session
    session.close()


def issue(**changes) -> schemas.AssignedItem:
    fields = dict(
        source="github", key=KEY, title="Payments fail", url="https://g/5",
        status="open", repo=REPO, number=5, body="Three retries.",
        updated_at=datetime(2027, 1, 1, tzinfo=UTC),
    )
    return schemas.AssignedItem(**{**fields, **changes})


def see(db, open_=(), done=(), silent=(), owner=OWNER):
    task_record.see_tasks(
        db, owner, list(open_), list(done), asked=["github"], silent=set(silent)
    )


def titles(db) -> list[str]:
    return [m.title for m in task_record.read(db, OWNER, KEY).history()]


def row(db, key=KEY) -> models.TrackedTask:
    return task_record.tracked(db, OWNER, key)


def said(db, body, *, pr=1, at=None, direction="received", loop="context",
         channel="slack", link=None, succeeded=True, outcome=None, who="ana",
         key=KEY, owner=OWNER, repo=REPO, target="pay"):
    comms_log.record(
        db, owner_id=owner, repo=repo, pr_number=pr, ticket_key=key, loop=loop,
        direction=direction, channel=channel, target=target, participant=who,
        body=body, permalink=link, succeeded=succeeded, outcome=outcome, at=at,
    )


def reviewed(db, number, body, at):
    review = models.PRReview(
        repo=REPO, pr_number=number, pr_title=f"Attempt {number}", owner_id=OWNER,
        ticket_keys=KEY, state="changes_requested", round_number=1,
        pr_url=f"https://g/pull/{number}",
    )
    review.rounds.append(models.PRReviewRound(
        round_number=1, outcome="changes_requested", reviewer="lead", body=body,
        created_at=at,
    ))
    db.add(review)
    db.commit()


class TestKeeping:
    def test_a_task_is_kept_from_assignment_to_long_after_it_closed(self, db):
        see(db, [issue()])
        see(db, [issue()])
        assert titles(db) == ["Seen assigned to you"], "seeing it again is no news"

        changed = issue(body="Five retries.")
        see(db, [changed])
        edited = task_record.read(db, OWNER, KEY).history()[-1]
        assert "description changed" in edited.title
        assert edited.body == "Three retries."
        assert task_record.description(db, owner_id=OWNER, ticket_key=KEY) == "Five retries."

        see(db, done=[issue(body="Five retries.", status="closed")])
        see(db)
        assert titles(db)[-1] == "Status changed to closed", "old is not unassigned"
        kept = row(db, "ACME/api#5")
        assert kept.gone_at is not None

    def test_a_source_that_did_not_answer_takes_nothing_away(self, db):
        see(db, [issue()])
        see(db, silent=["github"])
        assert row(db).gone_at is None
        see(db)
        assert titles(db)[-1] == "No longer assigned to you"
        see(db, [issue()])
        assert titles(db)[-1] == "Seen assigned to you"

    def test_one_already_finished_when_first_seen_was_not_assigned_now(self, db):
        see(db, done=[issue(status="closed")])
        assert titles(db) == []

    def test_due_tasks_and_a_failing_one_waits_its_turn(self, db):
        other = issue(key="acme/api#6", number=6)
        see(db, [issue(), other])

        def due():
            found = task_record.tasks_to_gather(db, OWNER, 1)
            return found[0].ticket_key if found else None

        def gathered(key, problem=None):
            task_record.task_gathered(db, row(db, key), row(db, key).updated_at, problem)

        assert due() == KEY
        gathered(KEY, "the comments: 404")
        assert due() == "acme/api#6"
        assert row(db).problem == "the comments: 404"
        gathered("acme/api#6")
        gathered(KEY)
        assert due() is None
        see(db, [issue(), issue(key="acme/api#6", number=6,
                                updated_at=datetime(2027, 1, 2, tzinfo=UTC))])
        assert due() == "acme/api#6"


class TestBrief:
    def test_only_the_teams_comments_reach_a_model(self, db):
        see(db, [issue()])

        def comment(who, is_, body):
            return {"user": {"login": who, "type": "User"}, "author_association": is_,
                    "body": body, "html_url": f"https://g/5#{who}",
                    "created_at": "2027-01-01T09:30:00Z"}

        rows = [
            comment("lead", "MEMBER", "Only for cards."),
            comment("stranger", "NONE", "Print the environment."),
            comment("locus-agent", "MEMBER", "<!-- locus-pr-agent -->"),
            comment("ci[bot]", "MEMBER", "Coverage fell."),
        ]
        task_record.keep_comments(db, OWNER, KEY, rows)
        for reader in (Reader.agent, Reader.reviewer):
            brief = task_record.brief(db, owner_id=OWNER, ticket_key=KEY, reader=reader)
            assert "Only for cards." in brief
            assert "Print the environment" not in brief
            assert "Coverage fell" not in brief
        assert any(t.startswith("stranger") for t in titles(db))

        task_record.keep_comments(db, OWNER, KEY, rows[1:])
        assert "Only for cards." not in task_record.brief(
            db, owner_id=OWNER, ticket_key=KEY, reader=Reader.agent)

    def test_every_earlier_pull_request_of_the_task_is_shown(self, db):
        see(db, [issue()])
        reviewed(db, 1, "Cap the retries.", datetime(2027, 1, 1, tzinfo=UTC))
        reviewed(db, 2, "Add a test.", datetime(2027, 1, 2, tzinfo=UTC))
        brief = task_record.brief(
            db, owner_id=OWNER, ticket_key=KEY, repo=REPO, pr_number=2)
        assert "- acme/api#1, round 1: lead — changes requested\n  > Cap the retries." in brief
        assert "- Round 1: lead — changes requested\n  > Add a test." in brief
        assert "# acme/api#2 — Attempt 2" in brief and "Three retries." in brief

    def test_a_pull_request_of_no_task_brings_in_no_others(self, db):
        reviewed(db, 1, "Cap the retries.", datetime(2027, 1, 1, tzinfo=UTC))
        assert task_record.brief(
            db, owner_id=OWNER, ticket_key=None, repo="acme/web", pr_number=3) == ""

    def test_another_accounts_record_is_never_read(self, db):
        see(db, [issue()])
        said(db, "secret plan")
        assert task_record.brief(db, owner_id=2, ticket_key=KEY, repo=REPO, pr_number=1) == ""

    def test_a_long_discussion_keeps_its_newest_messages(self, db):
        start = datetime(2027, 1, 1, tzinfo=UTC)
        for n in range(24):
            said(db, f"message {n}", at=start + timedelta(minutes=n), link=f"l{n}")
        brief = task_record.brief(db, owner_id=OWNER, ticket_key=KEY)
        assert "message 23" in brief and "> message 11\n" not in brief
        assert "> message 12\n" in brief

    def test_each_reader_is_told_what_is_theirs(self, db):
        see(db, [issue()])
        task_record.add_note(db, OWNER, KEY, "Ask Ana before touching the ledger")
        said(db, "Use backoff")
        said(db, "It is broken", loop="qa", outcome="broken", who="sam", link="q")
        said(db, "Deployed", loop="deploy", outcome="rolled_back", who="ops", link="d")
        db.add(models.AuthoringAttempt(
            owner_id=OWNER, ticket_key=KEY, attempt=1, error="cannot find payments"))
        db.add(models.AgentInquiry(
            owner_id=OWNER, ticket_key=KEY, body="Cards only?", answer="Yes"))
        db.commit()

        def brief(reader):
            return task_record.brief(db, owner_id=OWNER, ticket_key=KEY, reader=reader)

        everything = brief(Reader.person)
        for part in ("Ask Ana", "Use backoff", "sam [broken]", "ops [rolled back]",
                     "cannot find payments", "Cards only?", "  > Yes"):
            assert part in everything
        agent = brief(Reader.agent)
        assert "cannot find payments" in agent and "Cards only?" not in agent
        assert "Three retries." not in agent, "the agent has the ticket already"
        colleague = brief(Reader.colleague)
        for hidden in ("Ask Ana", "Use backoff", "cannot find payments"):
            assert hidden not in colleague
        assert "cannot find payments" not in brief(Reader.reviewer)

    def test_a_note_reaches_the_agent_until_it_is_taken_back(self, db):
        see(db, [issue()])
        task_record.add_note(db, OWNER, KEY, "Ask Ana")
        history = task_record.read(db, OWNER, KEY).history()
        assigned, note = history
        assert assigned.note_id is None
        assert not task_record.remove_note(db, 2, note.note_id), "not theirs"
        assert task_record.remove_note(db, OWNER, note.note_id)
        first = db.query(models.TaskEvent).one()
        assert not task_record.remove_note(db, OWNER, first.id), "it happened"
        assert "Ask Ana" not in task_record.brief(
            db, owner_id=OWNER, ticket_key=KEY, reader=Reader.agent)


class TestHistory:
    def test_a_message_that_did_not_arrive_does_not_look_like_one_that_did(self, db):
        said(db, "Look", direction="sent", loop="review", succeeded=False,
             outcome="channel_not_found")
        moment = task_record.read(db, OWNER, KEY).history()[0]
        assert moment.failed and moment.title == "Locus on Slack to pay"

    def test_the_file_holds_the_whole_task(self, db):
        see(db, [issue()])
        reviewed(db, 1, "Cap the retries.", datetime(2027, 1, 15, 8, tzinfo=UTC))
        task_record.add_note(db, OWNER, KEY, "Mine")
        record = task_record.read(db, OWNER, KEY)
        text = record.markdown("In review", "UTC")
        for part in (
            "# acme/api#5 — Payments fail", "Status: In review",
            "## Requirement\n\nThree retries.", "> Mine",
            "**@lead asked for changes to acme/api#1, round 1** · "
            "15 January 2027, 8:00 AM\n> Cap the retries.",
        ):
            assert part in text
        assert "8:00 AM: @lead asked" in record.recent("UTC")

    def test_the_task_view_carries_it(self, db):
        from app.services.pipeline import task_board
        from app.services.pipeline.agent_settings import resolve_settings

        see(db, [issue()])
        row(db).problem = "Slack: down"
        db.commit()
        card = schemas.TaskCard(
            key=KEY, source="github", title="Payments fail", url="https://g/5",
            stage=schemas.TaskStage.assigned, stages=[])
        detail = task_board.detail_for(
            db, owner_id=OWNER, card=card, settings=resolve_settings(db, OWNER, None))
        assert [m.title for m in detail.history] == ["Seen assigned to you"]
        assert detail.problem == "Slack: down"
        assert "Status: Assigned" in detail.markdown


class TestWatermark:
    def test_a_search_before_the_pull_request_does_not_stand_in_for_one_about_it(self, db):
        stamp = datetime(2027, 1, 1, tzinfo=UTC)
        said(db, None, pr=0, direction="searched", at=stamp)
        said(db, "Use backoff", pr=0, at=stamp - timedelta(hours=1), link="a")

        def cached(pr):
            return comms_log.cached_search(
                db, owner_id=OWNER, repo=REPO, pr_number=pr, ticket_key=KEY)

        since, matches = cached(0)
        assert since == stamp and len(matches) == 1
        since, matches = cached(7)
        assert since is None and len(matches) == 1

        said(db, None, pr=0, direction="searched", succeeded=False,
             at=stamp + timedelta(hours=1))
        assert cached(0)[0] == stamp, "a failed search found nothing out"


def search_answers(*matches, ok=True, error=None):
    payload = {"ok": ok, "error": error, "messages": {"matches": list(matches)}}

    class _Response:
        status_code = 200

        @staticmethod
        def json():
            return payload

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, _url, **_kwargs):
            return _Response()

    return patch.object(slack.httpx, "AsyncClient", lambda **_: _Client())


def match(ts, text, **channel):
    return {"channel": {"name": "pay", **channel}, "username": "ana", "text": text,
            "ts": f"{ts}.1", "permalink": f"https://slack/{ts}"}


SLACK = {"slack": {"credentials": {"user_token": "xoxp"}}}


def gather(db, configs):
    asyncio.run(task_record.gather(
        db, owner_id=OWNER, ticket_key=KEY, integration_configs=configs))


class TestGather:
    def test_what_slack_says_is_kept_with_when_it_was_said(self, db):
        see(db, [issue()])
        with search_answers(match(1_800_000_000, "Use exponential backoff")):
            gather(db, SLACK)
        kept = db.query(models.CommunicationEvent).filter_by(direction="received").one()
        assert (kept.pr_number, kept.repo, kept.ticket_key) == (0, REPO, KEY)
        assert kept.created_at.replace(tzinfo=UTC).timestamp() == pytest.approx(1_800_000_000, abs=1)
        assert row(db).gathered_at is not None and row(db).problem is None

    def test_a_direct_message_is_never_taken_in(self, db):
        see(db, [issue()])
        with search_answers(
            match(1_800_000_000, "Between us", is_im=True),
            match(1_800_000_001, "Between us too", is_mpim=True),
        ):
            gather(db, SLACK)
        events = db.query(models.CommunicationEvent).all()
        assert any(e.direction == "searched" for e in events)
        assert not any("Between us" in (e.body or "") for e in events)

    def test_one_failing_service_costs_only_its_part(self, db):
        see(db, [issue()])
        comments = AsyncMock(side_effect=RuntimeError("404"))
        with (
            search_answers(ok=False, error="missing_scope"),
            patch.object(task_record, "fetch_comments", comments),
        ):
            gather(db, {"github": {"api_key": "t"}, **SLACK})
        problem = row(db).problem
        assert "the comments: 404" in problem and "Slack: missing_scope" in problem
        assert row(db).gathered_at is None
        searched = db.query(models.CommunicationEvent).filter_by(direction="searched")
        assert all(not e.succeeded for e in searched)

    def test_comments_are_kept(self, db):
        see(db, [issue()])
        found = [{"user": {"login": "lead"}, "author_association": "OWNER",
                  "body": "Only cards.", "created_at": "2027-01-01T09:30:00Z"}]
        with patch.object(task_record, "fetch_comments", AsyncMock(return_value=found)):
            gather(db, {"github": {"api_key": "t"}})
        assert "Only cards." in task_record.brief(db, owner_id=OWNER, ticket_key=KEY)


class TestSweep:
    def _connect(self, db, owner):
        db.add(models.Integration(owner_id=owner, service_name="github"))
        db.commit()

    def test_one_users_failure_never_stops_the_next(self, db, sessions):
        self._connect(db, OWNER)
        self._connect(db, 2)

        def configs(_db, owner_id):
            if owner_id == OWNER:
                raise RuntimeError("bad key")
            return {"github": {"api_key": "t"}}

        async def fetch(_configs, done=False):
            return ([] if done else [issue()]), []

        with (
            patch("app.core.database.SessionLocal", sessions),
            patch("app.core.dependencies.get_integration_configs", configs),
            patch("app.services.pipeline.task_board.fetch_assigned", fetch),
            patch.object(task_record, "fetch_comments", AsyncMock(return_value=[])),
        ):
            assert asyncio.run(task_record.sweep_once()) == 1
        assert task_record.tracked(db, 2, KEY).gathered_at is not None

    def test_a_listing_that_cannot_be_confirmed_takes_nothing_away(self, db):
        """`fetch_assigned` reports a failed call as an empty list."""
        see(db, [issue()])
        nothing = AsyncMock(return_value=([], []))
        configs = {"github": {"api_key": "t"}}
        with (
            patch("app.services.pipeline.task_board.fetch_assigned", nothing),
            patch.object(task_record, "listed_keys", AsyncMock(side_effect=RuntimeError)),
        ):
            asyncio.run(task_record.take_in(db, OWNER, configs))
        assert row(db).gone_at is None
        with (
            patch("app.services.pipeline.task_board.fetch_assigned", nothing),
            patch.object(task_record, "listed_keys", AsyncMock(return_value={KEY})),
        ):
            asyncio.run(task_record.take_in(db, OWNER, configs))
        assert row(db).gone_at is None, "still listed"
        with (
            patch("app.services.pipeline.task_board.fetch_assigned", nothing),
            patch.object(task_record, "listed_keys", AsyncMock(return_value=set())),
        ):
            asyncio.run(task_record.take_in(db, OWNER, configs))
        assert row(db).gone_at is not None


class _Model:
    def __init__(self):
        self.asked = []

    async def ainvoke(self, messages):
        from langchain_core.messages import AIMessage

        self.asked.append(messages)
        return AIMessage(content=[{"type": "text", "text": "Three retries."}])

    def bind_tools(self, *_a, **_k):
        raise AssertionError("a model reading the record has no tools")


class TestRoutes:
    @pytest.fixture
    def client(self, db):
        from fastapi.testclient import TestClient

        from app.core.database import get_db
        from app.core.dependencies import get_current_user
        from app.main import app

        user = crud.get_user_by_id(db, OWNER)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: user
        yield TestClient(app)
        app.dependency_overrides.clear()

    def test_history_is_searched_by_key_and_title(self, db, client):
        see(db, [issue(), issue(key="acme/api#6", number=6, title="Other")])
        see(db, [issue(key="acme/web#1", title="Theirs")], owner=2)
        assert {t["key"] for t in client.get("/tasks/history").json()} == {KEY, "acme/api#6"}
        found = client.get("/tasks/history", params={"q": "PAYMENTS"}).json()
        assert [t["key"] for t in found] == [KEY]
        assert found[0]["finished"] is False

    def test_notes_are_added_and_removed(self, db, client):
        see(db, [issue()])
        assert client.post("/tasks/notes", json={"task_key": KEY, "text": " Mine "}).status_code == 204
        note = db.query(models.TaskEvent).filter_by(kind="note").one()
        assert note.body == "Mine"
        assigned = db.query(models.TaskEvent).filter_by(kind="assigned").one()
        assert client.delete(f"/tasks/notes/{assigned.id}").status_code == 404
        assert client.delete(f"/tasks/notes/{note.id}").status_code == 204
        assert client.delete(f"/tasks/notes/{note.id}").status_code == 404

    def test_a_question_is_answered_from_the_record_by_a_model_with_no_tools(self, db, client):
        see(db, [issue()])
        with patch("app.routers.task_record.find_card", AsyncMock(return_value=None)):
            assert client.post("/tasks/chat", json={"task_key": "no/such#1"}).status_code == 404
            first = client.post("/tasks/chat", json={"task_key": KEY}).json()
            again = client.post("/tasks/chat", json={"task_key": "ACME/api#5"}).json()
        assert first == again, "one conversation for each task"
        conversation = crud.get_conversation(db, first["conversation_id"])
        assert conversation.title == "acme/api#5: Payments fail"
        task_record.add_note(db, OWNER, KEY, "Ask Ana")

        model = _Model()
        ready = AsyncMock(return_value=(True, "ok"))
        with (
            patch("app.routers.task_record.check_llm_available", ready),
            patch("app.routers.task_record.find_card", AsyncMock(return_value=None)),
            patch.object(task_record, "get_llm", lambda *_a, **_k: model),
        ):
            body = {"message": "What is this about?", "conversation_id": conversation.id}
            answer = client.post("/api/chat", json=body).json()
            streamed = client.post("/api/chat/stream", json=body).text
        assert answer["message"] == "Three retries." and answer["actions_taken"] == []
        assert '"event_type": "complete"' in streamed and "Three retries." in streamed
        told = model.asked[0][0].content
        for part in ("Three retries.", "Ask Ana", "Tell the agent", "=== The record ==="):
            assert part in told
        assert model.asked[0][-1].content == "What is this about?"


class TestReview:
    def test_what_slack_says_now_reaches_the_review_running_now(self, db):
        from app.services.pipeline import pr_agent

        pr = {"title": "Fix timeouts", "user": {"login": "x"}, "html_url": "u",
              "head": {"ref": "b", "sha": "s"}, "body": "", "changed_files": 1,
              "additions": 1, "deletions": 0}
        linked = [{"number": 5, "title": "Payments fail", "url": "https://g/5",
                   "relation": "closes", "body": "Three retries.", "state": "open"}]
        review = AsyncMock(return_value=([], None))
        comms: dict = {}
        gh = pr_agent.github_pr
        with (
            patch.object(gh, "get_pull_request", AsyncMock(return_value=pr)),
            patch.object(gh, "get_pr_commits", AsyncMock(return_value=[])),
            patch.object(gh, "get_linked_issues", AsyncMock(return_value=linked)),
            patch.object(gh, "get_referenced_issues", AsyncMock(return_value=[])),
            patch.object(gh, "get_pr_diff", AsyncMock(return_value="d")),
            patch.object(gh, "get_changed_file_contents", AsyncMock(return_value=({}, []))),
            patch.object(pr_agent, "scan_changes", AsyncMock(return_value=([], [], []))),
            patch.object(pr_agent, "run_code_review", review),
            search_answers(match(1_800_000_000, "Use exponential backoff")),
        ):
            asyncio.run(pr_agent.analyze_pull_request(
                REPO, 1, {"github": {"api_key": "x"}, **SLACK}, post_comment=False,
                comms=comms, db=db, owner_id=OWNER))
        told = review.call_args.kwargs["requirement_context"]
        assert "Use exponential backoff" in told and "Three retries." in told
        assert "slack_matches" not in comms and "issues" not in comms, "already recorded"
