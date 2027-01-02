"""
The agent asking before it writes, and proposing to split work too large for one
review.

A note is honoured only from a run that changed nothing and was allowed to
write it, and it is never committed. Asking is not a try at the task.
"""

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models, schemas
from app.core.database import Base
from app.routers import agent_requests
from app.services.authoring import (
    asking,
    assignment_watch,
    authoring,
    authoring_flow,
    errands,
    hands,
    notes,
    upkeep,
)
from app.services.authoring import opencode_driver as driver
from app.services.authoring import workspace as ws
from app.services.integrations import github_pr
from app.services.pipeline.agent_settings import resolve_settings

KEY = "acme/api#5"
CONFIGS = {"github": {"api_key": "t"}, "slack": {"credentials": {"bot_token": "x"}}}


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path}/d.db", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


@pytest.fixture
def db(sessions):
    session = sessions()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def no_held_items():
    hands._held.clear()
    yield
    hands._held.clear()


@pytest.fixture
def world(monkeypatch):
    """GitHub, Slack and the classifier, recorded rather than reached."""
    seen = {"comments": [], "posted": [], "issues": [], "said": [], "judged": []}

    async def comment(token, repo, number, body):
        seen["comments"].append((repo, number, body))

    async def list_comments(token, repo, number):
        return seen["said"]

    async def create_issue(token, repo, title, body, assignee):
        if title == seen.get("fail_on"):
            raise RuntimeError("GitHub is down")
        seen["issues"].append((repo, title, body, assignee))
        return 20 + len(seen["issues"]) - 1

    async def login(token):
        return "dev"

    async def post(config, channel, text):
        seen["posted"].append((channel, text))
        return "C1", "100.1"

    async def replies(config, channel, ts):
        return seen.get("replies", [])

    async def judge(questions, said):
        seen["judged"].append(said)
        return "Only euros." in said

    monkeypatch.setattr(github_pr, "create_issue_comment", comment)
    monkeypatch.setattr(github_pr, "list_issue_comments", list_comments)
    monkeypatch.setattr(github_pr, "create_issue", create_issue)
    monkeypatch.setattr(github_pr, "get_authenticated_login", login)
    monkeypatch.setattr(asking, "post_message", post)
    monkeypatch.setattr(upkeep, "thread_replies", replies)
    monkeypatch.setattr(upkeep, "answers_it", judge)
    return seen


def defaults(db, **over):
    values = {"owner_id": 1, "authoring_mode": "autonomous", "slack_channel": "#dev", **over}
    db.add(models.PRAgentDefaults(**values))
    db.add(models.RepoWebhook(repo="acme/api", encrypted_secret="x", owner_id=1, enabled=1))
    db.commit()


def card(**over):
    values = {
        "key": KEY, "source": schemas.TaskSource.github, "title": "Cap retries",
        "url": "https://github.com/acme/api/issues/5", "description": "Cap them.",
        **over,
    }
    return schemas.TaskCard(**values)


class _Driver:
    name = "stub"

    def __init__(self, **result):
        self.result, self.requests = result, []

    async def author(self, request, integration_configs):
        self.requests.append(request)
        return authoring.AuthoringResult(driver=self.name, **self.result)


def use(monkeypatch, **result):
    stub = _Driver(**result)
    monkeypatch.setattr(authoring, "get_driver", lambda *a, **k: stub)
    return stub


async def start(db, task=None):
    return await authoring_flow.start_for_card(
        db, owner_id=1, card=task or card(),
        settings=resolve_settings(db, 1, None, ticket_key=KEY),
        integration_configs=CONFIGS,
    )


def request(**over):
    values = {"ticket_key": KEY, "title": "Cap retries", "repo": "acme/api", **over}
    return authoring.AuthoringRequest(**values)


class TestSplitList:
    REPOS = ["acme/api", "acme/web"]

    def split(self, *parts):
        return notes.parse_split(json.dumps(list(parts)), self.REPOS)

    def part(self, repo, *after):
        return {"repo": repo, "title": "T", "after": list(after)}

    def test_a_split_is_used_only_when_every_part_can_be_done(self):
        good = self.split(self.part("ACME/API"), self.part("acme/web", 0))
        assert (good[0].repo, good[1].after) == ("acme/api", [0])

        with pytest.raises(notes.BadSplit):
            self.split(self.part("acme/api"))
        with pytest.raises(notes.BadSplit, match="evil/repo"):
            self.split(self.part("acme/api"), self.part("evil/repo"))
        with pytest.raises(notes.BadSplit):
            # It would wait for ever.
            self.split(self.part("acme/api", 1), self.part("acme/web"))
        with pytest.raises(notes.BadSplit):
            notes.parse_split("not a list", self.REPOS)

    def test_the_files_are_taken_and_removed(self, tmp_path):
        (tmp_path / notes.QUESTIONS).write_text("Which currency?\n", encoding="utf-8")
        assert notes.take(tmp_path, []) == ("Which currency?", None)
        assert not (tmp_path / notes.QUESTIONS).exists()


class TestBrief:
    def test_answers_reach_the_agent_when_discussion_is_withheld(self, monkeypatch):
        monkeypatch.setenv("LOCUS_AUTHORING_CONTEXT", "ticket_only")
        prompt = driver.build_prompt(
            request(context="secret chat", answers=[("Which?", "Only euros.")]).scoped()
        )
        assert "Only euros." in prompt and "secret chat" not in prompt
        assert "Do not ask again" in prompt

    def test_asking_and_splitting_are_offered_only_when_allowed(self):
        plain = driver.build_prompt(request())
        assert notes.QUESTIONS not in plain and notes.SPLIT not in plain

        offered = driver.build_prompt(request(may_ask=True, may_split=["acme/api"]))
        assert notes.QUESTIONS in offered and notes.SPLIT in offered

    @pytest.mark.parametrize(
        "trigger, heading",
        [
            ("checks_failed", "# Failing checks"),
            ("conflict", "# Merge conflict"),
            ("deploy_failed", "# Failed deployment"),
        ],
    )
    def test_a_repair_is_its_own_brief(self, trigger, heading):
        prompt = driver.build_prompt(
            request(trigger=trigger, asks=["add orange"], failure="2 tests failed")
        )
        assert prompt.startswith(heading)
        assert "> 2 tests failed" in prompt and "Fix the cause of the failure" in prompt
        assert "## What reviewers have asked for" not in prompt

    def test_a_conflict_names_the_branch_to_merge(self):
        prompt = driver.build_prompt(request(trigger="conflict", base_branch="master"))
        assert "git merge origin/master" in prompt


class TestTheBound:
    def spend(self, db, trigger="initial", **result):
        authoring.record_attempt(
            db, owner_id=1, request=request(trigger=trigger),
            result=authoring.AuthoringResult(driver="stub", **result),
        )

    def test_asking_and_repairing_are_not_tries(self, db):
        defaults(db, autonomous_max_rounds=0)
        self.spend(db, questions="Which?")
        self.spend(db, split=[{"repo": "acme/api", "title": "T"}])
        self.spend(db, trigger="checks_failed")
        self.spend(db, trigger="conflict")

        settings = resolve_settings(db, 1, None, ticket_key=KEY)
        assert authoring.tries_spent(db, 1, KEY) == 0
        assert authoring.should_retry(
            db, owner_id=1, ticket_key=KEY, settings=settings
        )[0]

        self.spend(db, trigger="deploy_failed")
        assert not authoring.should_retry(
            db, owner_id=1, ticket_key=KEY, settings=settings
        )[0]


class TestAsking:
    @pytest.mark.asyncio
    async def test_a_question_is_stored_and_asked_in_both_places(
        self, db, world, monkeypatch
    ):
        defaults(db)
        stub = use(monkeypatch, questions="Which currency?", error="asked")

        await start(db)

        assert stub.requests[0].may_ask and stub.requests[0].may_split == ["acme/api"]
        asked = db.query(models.AgentInquiry).one()
        assert (asked.body, asked.slack_ts) == ("Which currency?", "100.1")
        repo, number, body = world["comments"][0]
        assert (repo, number) == ("acme/api", 5)
        assert body.startswith(asking.QUESTION_MARKER)
        assert world["posted"][0][1].startswith(":speech_balloon:")
        sent = db.query(models.CommunicationEvent).one()
        assert (sent.pr_number, sent.outcome) == (0, "asked")
        assert db.query(models.AuthoringAttempt).one().noted == 1

    @pytest.mark.asyncio
    async def test_it_asks_twice_at_most(self, db, world, monkeypatch):
        defaults(db)
        stub = use(monkeypatch, error="x")
        for n in range(2):
            db.add(models.AgentInquiry(
                owner_id=1, ticket_key=KEY, body=f"q{n}", answer="a",
                answered_at=datetime.now(UTC),
            ))
        db.commit()

        await start(db)

        assert stub.requests[0].may_ask is False
        assert len(stub.requests[0].answers) == 2

    @pytest.mark.asyncio
    async def test_a_second_run_on_one_item_is_refused(self, db, world, monkeypatch):
        defaults(db)
        use(monkeypatch)
        assert hands.take(1, KEY)

        with pytest.raises(authoring_flow.StartRefused) as refused:
            await start(db)
        assert refused.value.code == "busy"


def ask(db, **over):
    values = {
        "owner_id": 1, "ticket_key": KEY, "body": "Which currency?",
        "at": datetime.now(UTC) - timedelta(hours=1), **over,
    }
    db.add(models.AgentInquiry(**values))
    db.commit()
    return db.query(models.AgentInquiry).order_by(models.AgentInquiry.id.desc()).first()


def comment(association, body):
    return {
        "user": {"login": "lead"}, "author_association": association, "body": body,
        "created_at": datetime.now(UTC).isoformat(),
    }


class TestAnswers:
    @pytest.fixture
    def sweep(self, sessions, monkeypatch):
        monkeypatch.setattr(upkeep, "SessionLocal", sessions)
        monkeypatch.setattr(upkeep, "get_integration_configs", lambda db, owner: CONFIGS)
        return upkeep.sweep_once

    @pytest.mark.asyncio
    async def test_only_a_trusted_answer_counts_and_is_judged_once(
        self, db, world, sweep
    ):
        ask(db)
        world["said"] = [
            comment("NONE", "Only euros."),
            comment("OWNER", "<!-- locus-question -->\nOnly euros."),
            comment("MEMBER", "Let me check."),
        ]
        assert await sweep() == 0
        assert await sweep() == 0
        assert world["judged"] == ["Let me check."]

        world["said"].append(comment("MEMBER", "Only euros."))
        assert await sweep() == 1

        db.expire_all()
        assert db.query(models.AgentInquiry).one().answered_by == "lead"
        errand = db.query(models.AgentErrand).one()
        assert (errand.kind, errand.ticket_key) == ("start", KEY)

    @pytest.mark.asyncio
    async def test_a_thread_reply_answers_and_locus_own_does_not(self, db, world, sweep):
        ask(db, slack_channel="C1", slack_ts="100.1")
        world["replies"] = [
            {"ts": "100.1", "text": "Only euros."},
            {"ts": "100.2", "text": "Only euros.", "bot_id": "B1"},
        ]
        assert await sweep() == 0

        world["replies"].append({"ts": "100.3", "text": "Only euros.", "user": "U1"})
        assert await sweep() == 1

    @pytest.mark.asyncio
    async def test_a_parent_is_closed_once_every_part_is_finished(
        self, db, sweep, monkeypatch
    ):
        closed = []

        async def close(token, repo, number, text):
            closed.append((repo, number))
            return True

        monkeypatch.setattr(github_pr, "close_issue", close)
        for position, number in enumerate((20, 21)):
            db.add(models.TaskPart(
                owner_id=1, parent_key=KEY, position=position, repo="acme/api",
                title="T", ticket_key=f"acme/api#{number}",
            ))
        tracked = models.TrackedTask(
            owner_id=1, ticket_key="acme/api#20", source="github", title="a",
            status="closed",
        )
        db.add(tracked)
        db.commit()
        assert await sweep() == 0

        db.add(models.TrackedTask(
            owner_id=1, ticket_key="acme/api#21", source="github", title="b",
            status="closed",
        ))
        db.commit()
        assert await sweep() == 1
        assert closed == [("acme/api", 5)]

    @pytest.mark.asyncio
    async def test_the_person_can_answer_in_the_window(self, db, world):
        user = models.User(id=1, email="a@b.test", hashed_password="x")
        body = schemas.AgentAnswer(task_key=KEY, answer="Dollars")

        with pytest.raises(HTTPException) as missing:
            await agent_requests.answer_agent(body, user, db)
        assert missing.value.status_code == 404

        ask(db)
        assert (await agent_requests.answer_agent(body, user, db)).status_code == 204
        with pytest.raises(HTTPException) as late:
            await agent_requests.answer_agent(body, user, db)
        assert late.value.status_code == 409
        assert db.query(models.AgentErrand).count() == 1


PARTS = [
    {"repo": "acme/api", "title": "Store the limit", "body": "First."},
    {"repo": "acme/api", "title": "Use the limit", "body": "Then.", "after": [0]},
]


class TestSplitting:
    @pytest.fixture
    def user(self, monkeypatch):
        monkeypatch.setattr(agent_requests, "get_integration_configs", lambda db, o: CONFIGS)
        return models.User(id=1, email="a@b.test", hashed_password="x")

    async def decide(self, db, user, agree):
        return await agent_requests.decide_split(
            schemas.SplitDecision(task_key=KEY, agree=agree), user, db
        )

    @pytest.mark.asyncio
    async def test_nothing_is_opened_before_someone_agrees(self, db, world, monkeypatch):
        defaults(db)
        use(monkeypatch, split=PARTS, error="split")

        await start(db)

        assert world["issues"] == []
        assert asking.parts_of(db.query(models.AgentInquiry).one())[1].after == [0]

    @pytest.mark.asyncio
    async def test_it_can_be_applied_at_once(self, db, world, monkeypatch):
        defaults(db, split_without_asking=1)
        use(monkeypatch, split=PARTS, error="split")

        await start(db)

        assert [i[1] for i in world["issues"]] == ["Store the limit", "Use the limit"]
        assert db.query(models.AgentInquiry).one().answered_at is not None

    @pytest.mark.asyncio
    async def test_a_split_that_failed_halfway_goes_on_without_opening_twice(
        self, db, world, user
    ):
        ask(db, body="", parts_json=json.dumps(PARTS))
        world["fail_on"] = "Use the limit"

        with pytest.raises(HTTPException) as failed:
            await self.decide(db, user, True)
        assert failed.value.status_code == 502

        del world["fail_on"]
        assert (await self.decide(db, user, True)).status_code == 204

        assert [i[1] for i in world["issues"]] == ["Store the limit", "Use the limit"]
        assert world["issues"][1][3] == "dev"
        assert "Part 2 of 2 of acme/api#5" in world["issues"][1][2]
        assert [p.ticket_key for p in db.query(models.TaskPart).order_by(
            models.TaskPart.position
        )] == ["acme/api#20", "acme/api#21"]

    @pytest.mark.asyncio
    async def test_keeping_it_whole_has_it_written(self, db, user):
        ask(db, body="", parts_json=json.dumps(PARTS))

        await self.decide(db, user, False)

        assert db.query(models.AgentErrand).one().kind == "start"
        assert not asking.may_split(db, 1, KEY)

    def test_a_part_waits_for_the_one_before_it_to_merge(self, db):
        for position, number in enumerate((20, 21)):
            db.add(models.TaskPart(
                owner_id=1, parent_key=KEY, position=position, repo="acme/api",
                title="T", after_json=json.dumps([0] if position else []),
                ticket_key=f"acme/api#{number}",
            ))
        db.commit()

        def held(key):
            return assignment_watch.held_by_parts(db, owner_id=1, ticket_key=key)

        assert held(KEY) and not held("acme/api#20") and held("acme/api#21")

        db.add(models.PRReview(
            repo="acme/api", pr_number=1, owner_id=1, state="merged",
            ticket_keys="acme/api#20",
        ))
        db.commit()
        assert not held("acme/api#21")


class TestQueue:
    @pytest.mark.asyncio
    async def test_one_run_per_item_and_only_so_many_at_once(
        self, db, sessions, monkeypatch
    ):
        monkeypatch.setenv("LOCUS_AUTHORING_AT_ONCE", "2")
        for key in ("a/b#1", "A/B#1", "a/b#2", "a/b#3"):
            errands.queue(db, owner_id=1, ticket_key=key, kind="start")

        claimed = errands.claim(db)

        assert [key for _, _, key in claimed] == ["a/b#1", "a/b#2"]
        assert errands.claim(db) == []

    @pytest.mark.asyncio
    async def test_a_claimed_request_runs_and_is_dropped(
        self, db, sessions, monkeypatch
    ):
        ran = []

        async def start_for_key(session, *, owner_id, ticket_key, integration_configs):
            ran.append((owner_id, ticket_key, integration_configs))

        monkeypatch.setattr(errands, "SessionLocal", sessions)
        monkeypatch.setattr(errands, "get_integration_configs", lambda db, o: CONFIGS)
        monkeypatch.setattr(authoring_flow, "start_for_key", start_for_key)
        errands.queue(db, owner_id=1, ticket_key=KEY, kind="start")

        for task in errands.start_waiting():
            await task

        assert ran == [(1, KEY, CONFIGS)]
        assert db.query(models.AgentErrand).count() == 0
        assert not hands.busy(1, KEY)

    def test_what_a_dead_process_was_running_is_dropped(
        self, db, sessions, monkeypatch
    ):
        monkeypatch.setattr(errands, "SessionLocal", sessions)
        db.add(models.AgentErrand(owner_id=1, ticket_key=KEY, kind="start", state="running"))
        errands.queue(db, owner_id=1, ticket_key="a/b#2", kind="start")

        assert errands.drop_started() == 1
        assert db.query(models.AgentErrand).one().ticket_key == "a/b#2"


# --- the driver, on a real repository --------------------------------------


def _git(path, *args):
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    origin, source = tmp_path / "origin.git", tmp_path / "source"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
    _git(source, "config", "user.email", "dev@locus.test")
    _git(source, "config", "user.name", "Dev")
    (source / "README.md").write_text("# x\n", encoding="utf-8")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "initial")
    _git(source, "remote", "add", "origin", str(origin))
    _git(source, "push", "-u", "origin", "main")
    monkeypatch.setenv("LOCUS_WORKSPACE_ROOT", str(tmp_path / "work"))
    monkeypatch.delenv("LOCUS_ALLOW_IN_PLACE", raising=False)
    monkeypatch.setattr(ws, "check_origin_matches", lambda path, repo: None)

    async def opened(token, repo, **kwargs):
        return {"number": 7, "html_url": "u"}

    monkeypatch.setattr(github_pr, "create_pull_request", opened)
    return source


async def author(monkeypatch, source, writes, *, commit=False, **over):
    async def run(command, workspace, timeout=None):
        for name, text in writes.items():
            (Path(workspace) / name).write_text(text, encoding="utf-8")
        if commit:
            _git(workspace, "add", "-A", "-f")
            _git(workspace, "commit", "-m", "work")
        return 0, ""

    monkeypatch.setattr(driver, "run_agent", run)
    made = request(base_branch="main", settings={"source_path": str(source)}, **over)
    return await driver.OpenCodeDriver().author(made, CONFIGS)


class TestTheDriverTakesNotes:
    @pytest.mark.asyncio
    async def test_a_question_from_a_run_that_changed_nothing(self, checkout, monkeypatch):
        result = await author(
            monkeypatch, checkout, {notes.QUESTIONS: "Which?"}, may_ask=True
        )
        assert result.questions == "Which?" and result.noted and not result.opened
        assert not Path(result.workspace_path or "gone").exists()

    @pytest.mark.asyncio
    async def test_a_split_from_a_run_allowed_to(self, checkout, monkeypatch):
        result = await author(
            monkeypatch, checkout, {notes.SPLIT: json.dumps(PARTS)}, may_split=["acme/api"]
        )
        assert [p["title"] for p in result.split] == ["Store the limit", "Use the limit"]

    @pytest.mark.asyncio
    async def test_a_note_it_was_not_allowed_is_ignored(self, checkout, monkeypatch):
        result = await author(monkeypatch, checkout, {notes.QUESTIONS: "Which?"})
        assert result.questions is None and "no changes" in result.error

    @pytest.mark.asyncio
    async def test_a_note_beside_code_is_neither_asked_nor_committed(
        self, checkout, monkeypatch
    ):
        result = await author(
            monkeypatch, checkout,
            {notes.QUESTIONS: "Which?", "a.py": "x = 1\n"}, may_ask=True,
        )
        assert result.opened and not result.noted and result.files_changed == 1

    @pytest.mark.asyncio
    async def test_a_committed_note_is_refused(self, checkout, monkeypatch):
        result = await author(
            monkeypatch, checkout,
            {notes.QUESTIONS: "Which?", "a.py": "x = 1\n"}, commit=True, may_ask=True,
        )
        assert not result.opened and notes.QUESTIONS in result.error
