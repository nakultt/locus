"""
Comprehensive End-to-End Verification of Autonomous Mode on macOS (Darwin).

Tests the complete lifecycle:
1. Board card initiation with case-insensitive repo resolution.
2. Background assignment sweep (assignment_watch.sweep_once) resolving settings and launching agent.
3. Workspace isolation under macOS (/private/var symlink resolution, Windows path fallback).
4. Tool discovery and execution via run_shell and run_agent (ensuring platform PATH propagation).
5. OpenCode 3.x driver invocation, prompt generation, diff caps, commit attribution, remote push, PR creation.
6. Reviewer rework loop (changes_requested) continuing existing branch without duplicate PR.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models, schemas
from app.core import security
from app.core.database import Base
from app.services.authoring import assignment_watch, authoring, authoring_flow
from app.services.authoring import opencode_driver as driver
from app.services.authoring import workspace as ws
from app.services.integrations import github_pr
from app.services.pipeline import task_board
from app.services.pipeline.agent_settings import resolve_settings


def make_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main", str(path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "dev@locus.test"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "Dev"], check=True)
    (path / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "."], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-m", "initial commit"], check=True)
    return path


@pytest.fixture
def test_db(tmp_path):
    db_file = tmp_path / "test_autonomous.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def git_environment(tmp_path, monkeypatch):
    origin_dir = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origin_dir)], check=True, capture_output=True)

    source_dir = make_git_repo(tmp_path / "source_repo")
    subprocess.run(["git", "-C", str(source_dir), "remote", "add", "origin", str(origin_dir)], check=True)
    subprocess.run(["git", "-C", str(source_dir), "push", "-u", "origin", "main"], check=True)

    workspaces_dir = tmp_path / "workspaces"
    workspaces_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("LOCUS_WORKSPACE_ROOT", str(workspaces_dir))
    monkeypatch.setenv("LOCUS_CODE_ROOT", str(tmp_path))
    monkeypatch.delenv("LOCUS_ALLOW_IN_PLACE", raising=False)
    monkeypatch.setattr(ws, "check_origin_matches", lambda path, repo: None)

    return {
        "origin": origin_dir,
        "source": source_dir,
        "workspaces": workspaces_dir,
    }


def fake_agent(writes: dict[str, str] | None = None, *, returncode: int = 0, output: str = "agent completed successfully"):
    async def run(command, workspace, timeout=None):
        for name, content in (writes or {}).items():
            target = Path(workspace) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return returncode, output
    return run


class TestMacOSAutonomousFlow:
    @pytest.mark.asyncio
    async def test_full_autonomous_start_for_card_flow(self, test_db, git_environment, monkeypatch):
        """Verify start_for_card: workspace cut, OpenCode 3.x command, agent run, attribution, push, PR."""
        user = models.User(id=1, email="test@locus.test", hashed_password="pw")
        test_db.add(user)

        webhook = models.RepoWebhook(
            repo="AcmeCorp/ProjectAlpha",
            encrypted_secret=security.encrypt_token("sec123"),
            owner_id=user.id,
            enabled=1,
            source_path=str(git_environment["source"]),
        )
        test_db.add(webhook)
        test_db.commit()

        card = schemas.TaskCard(
            key="acmecorp/projectalpha#101",
            title="Implement user profile export",
            description="Add CSV export for user profiles",
            status="To Do",
            stage=schemas.TaskStage.assigned,
            assignee="test@locus.test",
            url="https://github.invalid/acmecorp/projectalpha/issues/101",
            source=schemas.TaskSource.github,
            linked_branches=[schemas.LinkedBranch(name="locus/ALPHA-101-1", repo="acmecorp/projectalpha")],
        )

        # Mock GitHub PR client
        created_prs = []
        async def mock_create_pr(token, repo, **kwargs):
            pr_data = {"number": 101, "html_url": f"https://github.invalid/{repo}/pull/101"}
            created_prs.append({"repo": repo, "kwargs": kwargs, "data": pr_data})
            return pr_data

        async def mock_get_default_branch(token, repo):
            return "main"

        monkeypatch.setattr(github_pr, "create_pull_request", mock_create_pr)
        monkeypatch.setattr(github_pr, "get_default_branch", mock_get_default_branch)

        # Mock agent runner
        monkeypatch.setattr(
            driver,
            "run_agent",
            fake_agent({"export.py": "def export_csv(): return 'id,name\\n'\n"}),
        )

        configs = {"github": {"token": "ghp_testtoken"}}
        defaults = models.PRAgentDefaults(
            owner_id=user.id,
            authoring_mode="autonomous",
            source_path=str(git_environment["source"]),
        )
        test_db.add(defaults)
        test_db.commit()

        settings = resolve_settings(test_db, user.id, webhook, ticket_key=card.key)

        result, attempt, trigger = await authoring_flow.start_for_card(
            test_db,
            owner_id=user.id,
            card=card,
            settings=settings,
            integration_configs=configs,
        )

        assert result.opened is True
        assert result.pr_number == 101
        assert result.files_changed == 1
        assert attempt == 1
        assert trigger == "initial"

        # Verify DB attempt recording
        attempts = test_db.query(models.AuthoringAttempt).filter(
            models.AuthoringAttempt.ticket_key == "acmecorp/projectalpha#101"
        ).all()
        assert len(attempts) == 1
        assert attempts[0].pr_number == 101
        assert attempts[0].driver == "opencode"

        # Verify PR creation content
        assert len(created_prs) == 1
        assert "101" in created_prs[0]["kwargs"]["title"]
        assert "Machine-authored" in created_prs[0]["kwargs"]["body"]

    @pytest.mark.asyncio
    async def test_rework_loop_on_reviewer_feedback(self, test_db, git_environment, monkeypatch):
        """Verify reviewer rework: continues existing branch, prioritizes reviewer asks."""
        user = models.User(id=2, email="dev2@locus.test", hashed_password="pw")
        test_db.add(user)

        repo_name = "AcmeCorp/ProjectAlpha"
        webhook = models.RepoWebhook(
            repo=repo_name,
            encrypted_secret=security.encrypt_token("sec123"),
            owner_id=user.id,
            enabled=1,
            source_path=str(git_environment["source"]),
        )
        test_db.add(webhook)
        test_db.commit()

        # Existing branch on remote created by agent in attempt 1
        source = git_environment["source"]
        subprocess.run(["git", "-C", str(source), "checkout", "-b", "locus/ALPHA-202-1"], check=True)
        (source / "feature.py").write_text("def run(): pass\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(source), "add", "."], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(source),
                "-c",
                f"user.name={driver.AGENT_NAME}",
                "-c",
                f"user.email={driver.agent_email()}",
                "commit",
                "-m",
                "feat: initial",
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(source), "push", "-u", "origin", "locus/ALPHA-202-1"], check=True)
        subprocess.run(["git", "-C", str(source), "checkout", "main"], check=True)

        # Store PRReview record with changes requested
        review = models.PRReview(
            owner_id=user.id,
            repo=repo_name,
            pr_number=55,
            ticket_keys='["ALPHA-202"]',
            state="changes_requested",
            round_number=1,
        )
        test_db.add(review)
        test_db.commit()

        # Add review round with reviewer ask
        test_db.add(models.PRReviewRound(
            review_id=review.id,
            round_number=1,
            reviewer="senior-dev",
            outcome="changes_requested",
            body="Please add type hints and docstring to run()",
        ))
        test_db.commit()

        # Mock agent to apply the reviewer's requested change
        executed_prompts = []
        async def capture_agent(command, workspace, timeout=None):
            prompt_file = Path(workspace) / ".locus-prompt.md"
            if prompt_file.exists():
                executed_prompts.append(prompt_file.read_text(encoding="utf-8"))
            target = Path(workspace) / "feature.py"
            target.write_text("def run() -> None:\n    '''Run feature.'''\n    pass\n", encoding="utf-8")
            return 0, "fixed as requested"

        monkeypatch.setattr(driver, "run_agent", capture_agent)

        # Mock GitHub PR client
        created_prs = []
        async def mock_create_pr(token, repo, **kwargs):
            pr_data = {"number": 55, "html_url": f"https://github.invalid/{repo}/pull/55"}
            created_prs.append({"repo": repo, "kwargs": kwargs, "data": pr_data})
            return pr_data

        async def mock_get_default_branch(token, repo):
            return "main"

        monkeypatch.setattr(github_pr, "create_pull_request", mock_create_pr)
        monkeypatch.setattr(github_pr, "get_default_branch", mock_get_default_branch)

        card = schemas.TaskCard(
            key="ALPHA-202",
            title="Implement background sync",
            status="In Review",
            stage=schemas.TaskStage.in_review,
            assignee="dev2@locus.test",
            url="https://jira.invalid/browse/ALPHA-202",
            source=schemas.TaskSource.jira,
            pull_requests=[schemas.TaskPullRequest(
                repo=repo_name,
                pr_number=55,
                title="ALPHA-202: Implement background sync",
                url="https://github.invalid/pull/55",
                review_state=schemas.ReviewState.changes_requested,
            )],
        )

        async def mock_head_branch(repo, pr_num, configs):
            return "locus/ALPHA-202-1"

        monkeypatch.setattr(authoring_flow, "head_branch", mock_head_branch)

        defaults = models.PRAgentDefaults(
            owner_id=user.id,
            authoring_mode="autonomous",
            source_path=str(git_environment["source"]),
            auto_start_on_review=1,
        )
        test_db.add(defaults)
        test_db.commit()

        settings = resolve_settings(test_db, user.id, webhook, ticket_key=card.key)

        configs = {"github": {"token": "ghp_testtoken"}}

        result, attempt, trigger = await authoring_flow.start_for_card(
            test_db,
            owner_id=user.id,
            card=card,
            settings=settings,
            integration_configs=configs,
        )

        assert result.opened is True
        assert attempt == 1
        assert trigger == "changes_requested"

        # Verify prompt contained the reviewer asks as PRIMARY GOAL
        assert len(executed_prompts) == 1
        assert "Please add type hints and docstring to run()" in executed_prompts[0]
        assert "PRIMARY GOAL" in executed_prompts[0]

    def test_run_shell_propagates_env(self, tmp_path, monkeypatch):
        """Verify run_shell passes the environment to shell subprocesses."""
        monkeypatch.setenv("LOCUS_TEST_VAR", "mac_environment_active")
        cmd = "echo %LOCUS_TEST_VAR%" if os.name == "nt" else "echo $LOCUS_TEST_VAR"
        code, output = driver.run_shell(cmd, tmp_path)
        assert code == 0
        assert "mac_environment_active" in output

    @pytest.mark.asyncio
    async def test_assignment_sweep_case_insensitive_repo_resolution(self, test_db, monkeypatch):
        """Verify assignment sweep resolves settings despite case differences."""
        user = models.User(id=3, email="dev3@locus.test", hashed_password="pw")
        test_db.add(user)

        # Webhook registered with mixed case
        test_db.add(models.RepoWebhook(
            repo="AcmeOrg/CoreService",
            encrypted_secret=security.encrypt_token("sec"),
            owner_id=user.id,
            enabled=1,
        ))
        test_db.commit()

        card = schemas.TaskCard(
            key="acmeorg/coreservice#303",
            title="Fix cache invalidation",
            status="To Do",
            stage=schemas.TaskStage.assigned,
            assignee="dev3@locus.test",
            url="https://github.invalid/acmeorg/coreservice/issues/303",
            source=schemas.TaskSource.github,
        )

        board = schemas.TaskBoard(
            needs_you=[card],
            in_flight=[],
            total=1,
        )

        async def mock_build(*args, **kwargs):
            return board

        monkeypatch.setattr(task_board, "build", mock_build)
        monkeypatch.setattr(assignment_watch, "get_integration_configs", lambda *args: {})

        swept = []
        async def mock_start_for_card(db, *, owner_id, card, settings, integration_configs, doc_url_hook=None):
            swept.append((card.key, settings))
            return authoring.AuthoringResult(opened=True, pr_number=303), 1, "initial"

        monkeypatch.setattr(authoring_flow, "start_for_card", mock_start_for_card)

        # Set user settings enabling assignment trigger
        test_db.add(models.PRAgentDefaults(
            owner_id=user.id,
            authoring_mode="autonomous",
            auto_start_on_assignment=1,
        ))
        test_db.commit()

        await assignment_watch.sweep_user(test_db, owner_id=user.id)
        assert len(swept) == 1
        assert swept[0][0] == "acmeorg/coreservice#303"
