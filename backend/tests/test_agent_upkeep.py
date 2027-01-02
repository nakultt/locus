"""
The agent keeping its own pull requests fit to merge.

Failing checks and conflicts are repaired on the branch already open, three
times for one pull request, and then a person is asked.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.core.database import Base
from app.services.authoring import (
    authoring,
    authoring_flow,
    errands,
    hands,
    upkeep,
)
from app.services.integrations import github_pr
from app.services.pipeline.agent_settings import resolve_settings

KEY = "acme/api#5"
CONFIGS = {"github": {"api_key": "t"}}


@pytest.fixture
def db(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/d.db", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(upkeep, "SessionLocal", sessions)
    monkeypatch.setattr(upkeep, "get_integration_configs", lambda db, o: CONFIGS)
    session = sessions()
    session.add(models.PRAgentDefaults(owner_id=1, authoring_mode="autonomous"))
    session.add(models.AuthoringAttempt(
        owner_id=1, ticket_key=KEY, repo="acme/api", pr_number=1, opened=1,
    ))
    session.commit()
    hands._held.clear()
    yield session
    session.close()


@pytest.fixture
def pull(monkeypatch):
    state = {"sha": "s1", "state": "open", "mergeable": True, "ci": "success"}

    async def get(token, repo, number):
        return {
            "state": state["state"], "mergeable": state["mergeable"],
            "head": {"sha": state["sha"]},
        }

    async def ci(token, repo, sha):
        return state["ci"], []

    async def failures(token, repo, sha):
        return "2 tests failed"

    monkeypatch.setattr(github_pr, "get_pull_request", get)
    monkeypatch.setattr(github_pr, "get_combined_ci_state", ci)
    monkeypatch.setattr(github_pr, "get_failures", failures)
    return state


def queued(db):
    rows = db.query(models.AgentErrand).all()
    found = [(r.kind, r.pr_number, r.said) for r in rows]
    db.query(models.AgentErrand).delete()
    db.commit()
    return found


class TestRepairs:
    @pytest.mark.asyncio
    async def test_repaired_until_a_person_has_to(self, db, pull):
        pull["ci"] = "pending"
        assert await upkeep.sweep_once() == 0, "not finished is not failed"

        pull["ci"] = "failure"
        assert await upkeep.sweep_once() == 1
        assert await upkeep.sweep_once() == 0, "once for each commit"
        assert queued(db) == [("checks", 1, "2 tests failed")]

        pull.update(sha="s2", ci="success", mergeable=False)
        assert await upkeep.sweep_once() == 1
        assert queued(db) == [("conflict", 1, None)]

        pull["sha"] = "s3"
        assert await upkeep.sweep_once() == 1
        pull["sha"] = "s4"
        assert await upkeep.sweep_once() == 0
        db.expire_all()
        trouble = db.query(models.PullTrouble).one()
        assert (trouble.tries, trouble.yours) == (4, 1)

        pull["mergeable"] = True
        await upkeep.sweep_once()
        db.expire_all()
        assert db.query(models.PullTrouble).count() == 0

    @pytest.mark.asyncio
    async def test_a_repair_that_changed_nothing_becomes_yours(self, db, pull):
        pull["ci"] = "failure"
        await upkeep.sweep_once()
        queued(db)
        db.query(models.PullTrouble).update(
            {"at": datetime.now(UTC) - timedelta(minutes=20)}
        )
        db.commit()

        await upkeep.sweep_once()

        db.expire_all()
        assert db.query(models.PullTrouble).one().yours == 1

    @pytest.mark.asyncio
    async def test_nothing_while_a_reviewer_waits_for_changes(self, db, pull):
        db.add(models.PRReview(
            repo="acme/api", pr_number=1, owner_id=1, state="changes_requested",
        ))
        db.commit()
        pull["ci"] = "failure"

        assert await upkeep.sweep_once() == 0

    @pytest.mark.asyncio
    async def test_one_failing_pull_request_does_not_stop_the_others(
        self, db, pull, monkeypatch
    ):
        db.add(models.AuthoringAttempt(
            owner_id=1, ticket_key="acme/api#6", repo="acme/api", pr_number=2, opened=1,
        ))
        db.commit()
        real = github_pr.get_pull_request

        async def get(token, repo, number):
            if number == 1:
                raise RuntimeError("gone")
            return await real(token, repo, number)

        monkeypatch.setattr(github_pr, "get_pull_request", get)
        pull["ci"] = "failure"

        assert await upkeep.sweep_once() == 1


class _Driver:
    name = "stub"

    def __init__(self, **result):
        self.result, self.requests = result, []

    async def author(self, request, integration_configs):
        self.requests.append(request)
        return authoring.AuthoringResult(driver=self.name, **self.result)


class TestRunningARepair:
    async def repair(self, db, monkeypatch, trigger, branch="locus/x-1", **result):
        stub = _Driver(**result)
        monkeypatch.setattr(authoring, "get_driver", lambda *a, **k: stub)

        async def head_branch(repo, number, configs):
            return branch

        monkeypatch.setattr(authoring_flow, "head_branch", head_branch)
        await authoring_flow.repair(
            db, owner_id=1, repo="acme/api", pr_number=1, ticket_key=KEY,
            trigger=trigger, failure="boom", integration_configs=CONFIGS,
        )
        return stub.requests

    @pytest.mark.asyncio
    async def test_checks_are_repaired_on_the_branch_and_past_the_bound(
        self, db, monkeypatch
    ):
        db.query(models.PRAgentDefaults).update({"autonomous_max_rounds": 0})
        db.commit()

        sent = await self.repair(db, monkeypatch, "checks_failed", error="no")

        assert (sent[0].existing_branch, sent[0].trigger) == ("locus/x-1", "checks_failed")
        assert sent[0].failure == "boom" and not sent[0].may_ask
        assert not resolve_settings(db, 1, None, ticket_key=KEY).handed_back

    @pytest.mark.asyncio
    async def test_no_branch_no_second_pull_request(self, db, monkeypatch):
        assert await self.repair(db, monkeypatch, "conflict", branch=None) == []

    @pytest.mark.asyncio
    async def test_a_failed_deployment_opens_a_new_one(self, db, monkeypatch):
        sent = await self.repair(db, monkeypatch, "deploy_failed", opened=True, pr_number=2)
        assert (sent[0].existing_branch, sent[0].trigger) == (None, "deploy_failed")

    @pytest.mark.asyncio
    async def test_the_switch_turns_it_off(self, db, monkeypatch):
        db.query(models.PRAgentDefaults).update({"auto_start_on_checks": 0})
        db.commit()
        assert await self.repair(db, monkeypatch, "checks_failed") == []

    @pytest.mark.asyncio
    async def test_a_queued_repair_reaches_the_same_path(self, db, monkeypatch):
        seen = []

        async def repair(session, **kwargs):
            seen.append((kwargs["trigger"], kwargs["failure"]))

        monkeypatch.setattr(authoring_flow, "repair", repair)
        monkeypatch.setattr(errands, "SessionLocal", upkeep.SessionLocal)
        monkeypatch.setattr(errands, "get_integration_configs", lambda db, o: CONFIGS)
        errands.queue(db, owner_id=1, ticket_key=KEY, kind="deploy", said="why")

        for task in errands.start_waiting():
            await task

        assert seen == [("deploy_failed", "why")]
