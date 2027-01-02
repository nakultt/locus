"""
Following a merged change to staging and production.

GitHub, Slack and the model are faked; the database and everything between
them are real.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models, schemas
from app.services.integrations import github_deploys
from app.services.pipeline import merge_actions, qa_feedback, releases, review_flow
from app.services.pipeline.agent_settings import resolve_settings

REPO, OWNER = "acme/widget", 1
CONFIGS = {
    "github": {"api_key": "ghp_x"},
    "slack": {"api_key": "xoxb-x", "credentials": {"bot_token": "xoxb-x"}},
}


@pytest.fixture
def db(tmp_path):
    from app.core.database import Base

    engine = create_engine(
        f"sqlite:///{tmp_path}/r.db", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


class World:
    """What GitHub, Slack and the model would answer."""

    def __init__(self):
        self.deployments: list[tuple[str, str]] = []  # (sha, state), newest first
        self.posts: list[dict] = []
        self.replies: list[dict] = []
        self.errands: list[dict] = []
        self.paths = ["src/pay.py"]
        self.paths_fail = False
        self.post_fails = False
        self.model_down = False
        self.broken_repos: set[str] = set()

    def texts(self):
        return [p["text"] for p in self.posts]


@pytest.fixture
def world(monkeypatch):
    w = World()

    async def pull(token, repo, number):
        return {
            "merge_commit_sha": f"merged{number}", "title": "Pay twice",
            "html_url": f"https://g/{repo}/pull/{number}",
        }

    async def deployments(token, repo, environment):
        if repo in w.broken_repos:
            raise RuntimeError("GitHub is down")
        return [{"id": i, "sha": sha} for i, (sha, _) in enumerate(w.deployments)]

    async def deployment_status(token, repo, deployment_id):
        return {"state": w.deployments[deployment_id][1], "log_url": "https://g/run"}

    async def contains(token, repo, commit, version):
        return version in (commit, "newer")

    async def run_failures(token, repo, link):
        return "Error: no such column"

    async def changed_paths(token, repo, number):
        if w.paths_fail:
            raise RuntimeError("no")
        return w.paths

    async def post(config, channel, text, thread_ts=None):
        if w.post_fails:
            raise RuntimeError("channel_not_found")
        w.posts.append({"channel": channel, "text": text, "thread_ts": thread_ts})
        return "C9", f"100.{len(w.posts)}"

    async def replies(config, channel, thread, since):
        return w.replies

    class Model:
        async def ainvoke(self, prompt):
            if w.model_down:
                raise RuntimeError("connection error")
            said = prompt.split("---")[1]
            verdict = next(
                (v for v in ("deployed", "failed", "blocked") if v in said), "other"
            )
            return f'{{"verdict": "{verdict}"}}'

    monkeypatch.setattr(releases.github_pr, "get_pull_request", pull)
    monkeypatch.setattr(github_deploys, "deployments", deployments)
    monkeypatch.setattr(github_deploys, "deployment_status", deployment_status)
    monkeypatch.setattr(github_deploys, "contains", contains)
    monkeypatch.setattr(github_deploys, "run_failures", run_failures)
    monkeypatch.setattr(github_deploys, "changed_paths", changed_paths)
    monkeypatch.setattr(releases, "_slack_post", post)
    monkeypatch.setattr(releases, "_slack_replies", replies)
    monkeypatch.setattr(releases, "get_llm", lambda **kw: Model())
    monkeypatch.setattr(
        releases.errands, "queue", lambda db, **kw: w.errands.append(kw)
    )
    monkeypatch.setattr(releases, "get_integration_configs", lambda db, owner: CONFIGS)
    return w


def _defaults(db, owner=OWNER, **fields):
    values = {"devops_slack_channel": "#deploys", "devops_contacts": "asha"} | fields
    db.add(models.PRAgentDefaults(owner_id=owner, **values))
    db.commit()


async def _hand_over(db, step="production", number=1, tested=True, owner=OWNER, repo=REPO):
    await releases.hand_over(
        db, owner_id=owner, settings=resolve_settings(db, owner, None),
        configs=CONFIGS, step=step, repo=repo, pr_number=number,
        ticket_key=f"{repo}#5", tested=tested,
    )


def _release(db, step="production"):
    db.expire_all()
    return db.query(models.Release).filter(models.Release.step == step).one_or_none()


async def _sweep(db, owner=OWNER):
    return await releases.follow_owner(db, owner)


async def _devops(db, world, ts, words):
    world.replies = [{"ts": ts, "user": "UOPS", "text": words}]
    await _sweep(db)


def _events(db, **by):
    return db.query(models.CommunicationEvent).filter_by(loop="deploy", **by).all()


def _analysed(db, number=1):
    result = schemas.PRAnalysisResult(context=schemas.PRContext(
        repo=REPO, pr_number=number, title="Pay twice", author="dev",
        url="https://g/pull/1", files_changed=1, additions=1, deletions=0,
        linked_issues=[schemas.LinkedIssue(
            number=5, title="Pay", url="https://g/5", state="open", relation="closes",
        )],
    ))
    db.add(models.PRJob(
        repo=REPO, pr_number=number, action="merged", status="completed",
        result_json=result.model_dump_json(), owner_id=OWNER,
    ))
    db.commit()


# --- judging ---------------------------------------------------------------

def _row(state, verified):
    return models.Release(state=state, verified=int(verified))


@pytest.mark.parametrize("state,verified,seen,moved", [
    ("waiting", False, "live", "live"),
    ("live", False, "live", "live"),  # now it is confirmed
    ("live", True, "live", None),
    ("waiting", False, "without", None),  # the version before it still runs
    ("live", False, "without", None),  # GitHub may not know of that deployment
    ("live", True, "without", "rolled_back"),
    ("failed", False, "failed", None),  # it was said once
    ("rolled_back", False, "live", "live"),
    ("waiting", False, "nothing", None),
])
def test_a_deployment_moves_a_change_only_when_it_says_something(
    state, verified, seen, moved
):
    result = releases.judge(_row(state, verified), (seen, None))
    assert (result[0] if result else None) == moved


def test_files_that_need_care_are_pointed_out():
    paths = ["src/pay.py", "backend/migrations/031_add.sql", "Dockerfile", "web/package.json"]
    assert releases.worth_a_look(paths) == (
        ["backend/migrations/031_add.sql"], ["Dockerfile", "web/package.json"],
    )


def test_slack_times_compare_as_numbers():
    assert releases.later("100.10", "100.9")
    assert not releases.later("99.9", "100.1")


def test_locus_deploy_posts_are_not_discussion():
    for text in (
        ":ship: *Ready for production*",
        ":rotating_light: *a#1*: GitHub shows that the deployment failed.",
        ":speech_balloon: a question",
        "This is Locus, answering for Sam.",
    ):
        assert review_flow.is_own_slack_notification(text)


# --- the asking ------------------------------------------------------------

async def test_a_change_is_handed_over_once_and_devops_asked_once(db, world):
    _defaults(db)
    world.paths = ["a/migrations/1.sql", "Dockerfile"]

    await _hand_over(db)
    await _hand_over(db)
    await _sweep(db)

    assert db.query(models.Release).count() == 1
    (asked,) = world.texts()
    assert asked.startswith(":ship: @asha *Ready for production*")
    assert "`merged1`" in asked and "the testers signed it off" in asked
    assert "*Changes the database:* `a/migrations/1.sql`" in asked
    assert "*Changes settings or dependencies:* `Dockerfile`" in asked
    assert "revert `merged1`" in asked and "Reply in this thread" in asked
    release = _release(db)
    assert (release.sha, release.slack_ts, release.slack_channel) == ("merged1", "100.1", "C9")
    (event,) = _events(db, direction="sent")
    assert (event.body, event.outcome) == (asked, "ready_to_deploy")


async def test_a_repository_that_is_not_deployed_has_no_release(db, world):
    await _hand_over(db)
    assert db.query(models.Release).count() == 0 and not world.posts


async def test_unlisted_files_are_said_not_passed_over(db, world):
    _defaults(db)
    world.paths_fail = True
    await _hand_over(db)
    assert "could not be listed" in world.texts()[0]


async def test_a_failed_send_is_recorded_and_not_repeated(db, world):
    _defaults(db)
    world.post_fails = True
    await _hand_over(db)
    world.post_fails = False
    await _sweep(db)
    assert not world.posts
    (event,) = _events(db, direction="sent")
    assert not event.succeeded and "channel_not_found" in event.outcome
    assert _release(db).asked_at is not None


async def test_staging_is_asked_only_after_it_has_had_time(db, world):
    _defaults(db, staging_environment="staging")
    await _hand_over(db, step="staging")
    await _sweep(db)
    assert not world.posts

    _release(db, "staging").at = datetime.now(UTC) - timedelta(minutes=21)
    db.commit()
    await _sweep(db)
    assert "*Ready for staging*" in world.texts()[0]
    assert "testers are asked once it is there" in world.texts()[0]


async def test_nobody_is_asked_about_an_old_change(db, world):
    _defaults(db, staging_environment="staging")
    await _hand_over(db, step="staging")
    _release(db, "staging").at = datetime.now(UTC) - timedelta(days=4)
    db.commit()
    await _sweep(db)
    assert not world.posts


# --- following -------------------------------------------------------------

async def test_a_tested_change_is_followed_until_production_has_it(db, world):
    _defaults(db)
    await _hand_over(db)

    await _devops(db, world, "300.1", "on it")
    assert _release(db).state == "waiting"
    await _devops(db, world, "300.2", "blocked, the database is being moved")
    release = _release(db)
    assert release.state == "blocked" and "being moved" in release.detail

    # Said, and not seen on GitHub.
    await _devops(db, world, "300.3", "deployed")
    assert (_release(db).state, _release(db).verified) == ("live", 0)

    # Seen: and said once in the thread, however often it is looked at.
    before = len(world.posts)
    world.deployments = [("newer", "pending"), ("merged1", "success")]
    await _devops(db, world, "300.3", "deployed")
    await _devops(db, world, "300.3", "deployed")
    assert len(world.posts) == before + 1
    assert world.texts()[-1].startswith(":white_check_mark:")
    assert world.posts[-1]["thread_ts"] == "100.1"
    assert _release(db).verified == 1
    assert len(_events(db, direction="received", channel="slack")) == 3

    # Production is put back to something older.
    world.deployments.insert(0, ("older", "success"))
    await _sweep(db)
    assert _release(db).state == "rolled_back"


async def test_a_reply_the_model_could_not_read_waits(db, world):
    _defaults(db)
    await _hand_over(db)
    world.model_down = True
    await _devops(db, world, "300.1", "deployed")
    assert _release(db).state == "waiting" and not _events(db, direction="received")

    world.model_down = False
    await _sweep(db)
    assert _release(db).state == "live"


async def test_the_bots_own_replies_are_not_heard(db, world):
    _defaults(db)
    await _hand_over(db)
    world.replies = [
        {"ts": "300.1", "bot_id": "B1", "text": "deployed"},
        {"ts": "300.2", "subtype": "message_changed", "text": "deployed"},
        {"ts": "100.1", "user": "U", "text": "deployed"},
    ]
    await _sweep(db)
    assert _release(db).state == "waiting"


async def test_a_failed_deployment_is_found_and_left_to_the_agent(db, world):
    _defaults(db)
    world.deployments = [("merged1", "failure")]
    await _hand_over(db)
    await _sweep(db)
    await _sweep(db)

    release = _release(db)
    assert (release.state, release.link, release.who) == ("failed", "https://g/run", "GitHub")
    (errand,) = world.errands
    assert errand["kind"] == "deploy" and errand["ticket_key"] == f"{REPO}#5"
    assert errand["pr_number"] == 1
    assert "Deploying to production failed" in errand["said"]
    assert "https://g/run" in errand["said"] and "no such column" in errand["said"]


async def test_one_unreadable_release_does_not_stop_the_others(db, world):
    _defaults(db)
    await _hand_over(db, repo="acme/down")
    await _hand_over(db, number=2)
    world.broken_repos = {"acme/down"}
    world.deployments = [("merged2", "success")]
    await _sweep(db)
    states = {r.repo: r.state for r in db.query(models.Release)}
    assert states == {"acme/down": "waiting", REPO: "live"}
    health = db.query(models.IntegrationHealth).filter_by(service_name="github").one()
    assert health.last_failure_at and health.last_success_at


async def test_one_accounts_failure_does_not_stop_the_next(db, world, monkeypatch):
    _defaults(db)
    _defaults(db, owner=2)
    await _hand_over(db)
    await _hand_over(db, owner=2)
    world.deployments = [("merged1", "success")]

    def configs(session, owner):
        if owner == OWNER:
            raise RuntimeError("bad credential")
        return CONFIGS

    monkeypatch.setattr(releases, "get_integration_configs", configs)
    monkeypatch.setattr(releases, "SessionLocal", sessionmaker(bind=db.get_bind()))
    await releases.sweep_once()
    db.expire_all()
    assert {r.owner_id: r.state for r in db.query(models.Release)} == {1: "waiting", 2: "live"}


# --- testers ---------------------------------------------------------------

async def test_testers_are_asked_once_staging_has_the_change(db, world, monkeypatch):
    _defaults(db, staging_environment="staging", slack_channel="#qa")
    _analysed(db)
    asked = []

    async def brief(result, asks=None):
        return "check it"

    async def thread(config, channel, result, text):
        asked.append(channel)
        return "150.1", "C1", f":test_tube: *Ready to test* {text}"

    monkeypatch.setattr(merge_actions, "draft_qa_brief", brief)
    monkeypatch.setattr(merge_actions, "post_qa_thread", thread)

    await _hand_over(db, step="staging", tested=False)
    await _sweep(db)
    assert not asked

    world.deployments = [("merged1", "success")]
    for _ in range(3):
        await _sweep(db)

    assert asked == ["#qa"]
    qa = db.query(models.QAThread).one()
    assert (qa.slack_thread_ts, qa.slack_channel, qa.issue_numbers_json) == ("150.1", "C1", "[5]")
    event = db.query(models.CommunicationEvent).filter_by(loop="qa").one()
    assert event.ticket_key == f"{REPO}#5" and "check it" in event.body
    assert _release(db) is None


async def test_without_testers_staging_goes_on_to_production(db, world):
    _defaults(db, staging_environment="staging")
    await _hand_over(db, step="staging", tested=False)
    await _devops(db, world, "300.1", "nothing yet")
    world.deployments = [("merged1", "success")]
    await _sweep(db)
    await _sweep(db)
    assert _release(db).step == "production"
    assert "no tester was asked" in world.texts()[-1]


@pytest.mark.parametrize("close_on_signoff", [False, True])
async def test_a_sign_off_hands_the_change_to_production(
    db, world, monkeypatch, close_on_signoff
):
    _defaults(db)

    async def works(text):
        return qa_feedback.Verdict.WORKS, "ok"

    async def closed(*args):
        return True, "closed"

    monkeypatch.setattr(qa_feedback, "classify_reply", works)
    monkeypatch.setattr(qa_feedback, "close_github_issue", closed)

    for _ in range(2):
        await qa_feedback.handle_qa_reply(
            "works", CONFIGS, REPO, "https://g/pull/1", [], [5], pr_number=1,
            close_on_signoff=close_on_signoff, project_board_sync=False,
            db=db, owner_id=OWNER,
        )

    release = _release(db)
    assert (release.tested, release.ticket_key) == (1, f"{REPO}#5")
    assert len(world.posts) == 1


async def test_work_that_is_not_deployed_ends_with_the_testers(db, world, monkeypatch):
    async def works(text):
        return qa_feedback.Verdict.WORKS, "ok"

    monkeypatch.setattr(qa_feedback, "classify_reply", works)
    await qa_feedback.handle_qa_reply(
        "works", CONFIGS, REPO, "https://g/pull/1", [], [5], pr_number=1,
        project_board_sync=False, db=db, owner_id=OWNER,
    )
    assert db.query(models.Release).count() == 0


# --- at merge --------------------------------------------------------------

@pytest.mark.parametrize("fields,step,testers_now", [
    ({"staging_environment": "staging", "slack_channel": "#qa"}, "staging", False),
    ({}, "production", True),
    ({"slack_channel": "#qa"}, None, True),
])
async def test_what_a_merge_does(db, world, monkeypatch, fields, step, testers_now):
    from app.routers import webhooks

    _defaults(db, close_on_qa_signoff=1, **fields)
    captured = {}

    async def analyze(**kwargs):
        return schemas.PRAnalysisResult(context=schemas.PRContext(
            repo=REPO, pr_number=1, title="T", author="a", url="https://x",
            files_changed=1, additions=1, deletions=1,
        ))

    async def merge(result, configs, **kwargs):
        captured.update(kwargs)
        return schemas.MergeActionResult()

    monkeypatch.setattr(webhooks, "analyze_pull_request", analyze)
    monkeypatch.setattr(webhooks, "run_merge_actions", merge)
    monkeypatch.setattr(webhooks, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(webhooks, "get_integration_configs", lambda db, owner: {})
    job = models.PRJob(
        repo=REPO, pr_number=1, action=webhooks.MERGE_ACTION,
        status="queued", owner_id=OWNER,
    )
    db.add(job)
    db.commit()

    await webhooks.run_pr_job(job.id)

    db.expire_all()
    assert job.status == "completed", job.error
    assert captured["qa_slack_channel"] == (fields.get("slack_channel") if testers_now else None)
    assert db.query(models.QAThread).count() == int(testers_now)
    assert [r.step for r in db.query(models.Release)] == ([step] if step else [])


# --- the client ------------------------------------------------------------

async def test_a_failing_job_log_is_found_and_trimmed(monkeypatch):
    asked = []

    async def get(token, path, **params):
        asked.append(path)
        if path.endswith("/jobs"):
            return {"jobs": [{"id": 7, "conclusion": "failure"}]}
        raise AssertionError(path)

    async def text(token, path):
        asked.append(path)
        return "2027-01-01T00:00:00.1Z \x1b[31mboom\x1b[0m\n" * 2

    monkeypatch.setattr(github_deploys, "_json", get)
    monkeypatch.setattr(github_deploys, "_text", text)
    said = await github_deploys.run_failures("t", REPO, "https://g/o/r/actions/runs/3")
    assert said == "boom\nboom"
    assert asked == [f"/repos/{REPO}/actions/runs/3/jobs", f"/repos/{REPO}/actions/jobs/7/logs"]
    assert await github_deploys.run_failures("t", REPO, "https://elsewhere") == ""
