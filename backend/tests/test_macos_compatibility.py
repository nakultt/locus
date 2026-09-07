"""
Tests ensuring Locus components operate reliably on macOS (Darwin) environments.

Covers:
1. Environment PATH augmentation for macOS Homebrew / user binaries.
2. Windows path detection and fallback on POSIX systems.
3. Semgrep symlink resolution (/var -> /private/var on macOS).
4. Case-insensitive GitHub webhook repo matching (in database queries & HTTP endpoint).
5. OpenCode driver invocation syntax and platform path injection.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app import main, models
from app.core import security
from app.core.database import Base, get_db
from app.core.platform import (
    ensure_platform_paths,
    is_windows_path,
    safe_code_root,
    safe_workspace_root,
)
from app.models import RepoWebhook
from app.services.authoring.opencode_driver import OpenCodeDriver
from app.services.pipeline.security_scan import _find_binary


class TestPlatformPaths:
    def test_ensure_platform_paths_idempotent(self):
        ensure_platform_paths()
        first_pass = os.environ.get("PATH", "")
        ensure_platform_paths()
        second_pass = os.environ.get("PATH", "")
        assert first_pass == second_pass

    def test_ensure_platform_paths_injects_darwin_paths(self, tmp_path):
        brew_bin = tmp_path / "opt" / "homebrew" / "bin"
        brew_bin.mkdir(parents=True)

        fake_env = {"PATH": "/usr/bin:/bin"}
        with patch.dict(os.environ, fake_env, clear=True):
            with patch("app.core.platform.STANDARD_POSIX_BIN_DIRS", (brew_bin,)):
                ensure_platform_paths(force_posix=True)
                assert str(brew_bin) in os.environ["PATH"]


class TestWindowsPathGuardsOnPosix:
    @pytest.mark.parametrize(
        "val, expected",
        [
            ("E:\\locus-workspaces", True),
            ("c:\\users\\foo", True),
            ("D:/projects/locus", True),
            ("/var/folders/xyz", False),
            ("/tmp/locus", False),
            ("relative/path", False),
            ("", False),
        ],
    )
    def test_is_windows_path(self, val, expected):
        assert is_windows_path(val) == expected

    def test_safe_workspace_root_on_posix(self, monkeypatch):
        monkeypatch.setenv("LOCUS_WORKSPACE_ROOT", "E:\\locus-workspaces")
        root = safe_workspace_root(is_posix=True)
        # Must NOT create or use a directory containing "E:\" as a relative path
        assert "E:" not in str(root)
        assert root.name == "locus-workspaces"

    def test_safe_workspace_root_on_windows(self, monkeypatch):
        monkeypatch.setenv("LOCUS_WORKSPACE_ROOT", "C:\\locus-workspaces")
        root = safe_workspace_root(is_posix=False)
        assert str(root).lower().startswith("c:")

    def test_safe_code_root_on_posix(self, monkeypatch):
        monkeypatch.setenv("LOCUS_CODE_ROOT", "E:\\Github")
        root = safe_code_root(is_posix=True)
        assert root is None

    def test_safe_code_root_valid_posix(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LOCUS_CODE_ROOT", str(tmp_path))
        with patch("app.core.platform.is_windows_path", return_value=False):
            root = safe_code_root(is_posix=True)
            assert root == tmp_path.resolve()


class TestSemgrepMacOSSymlinkResolution:
    def test_relative_path_resolution_with_symlinked_root(self, tmp_path):
        """
        On macOS, /var is a symlink to /private/var.
        When Semgrep canonicalizes paths, it returns /private/var/folders/...
        Our resolution logic must correctly strip the root whether symlinked or not.
        """
        real_dir = tmp_path / "real_store"
        real_dir.mkdir()
        symlink_dir = tmp_path / "symlink_store"
        try:
            symlink_dir.symlink_to(real_dir, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("Symlinks not supported on this filesystem / OS privilege level")

        repo_dir = symlink_dir / "my_repo"
        repo_dir.mkdir()
        file_path = repo_dir / "app" / "main.py"
        file_path.parent.mkdir(parents=True)
        file_path.write_text("print('hello')", encoding="utf-8")

        # Canonical path as Semgrep would report it
        semgrep_reported_path = str((real_dir / "my_repo" / "app" / "main.py").resolve())

        # Test resolution using the technique applied in security_scan.py:
        temp_root = symlink_dir.resolve()
        resolved_p = Path(semgrep_reported_path).resolve()
        rel_path = str(resolved_p.relative_to(temp_root)).replace("\\", "/")

        assert rel_path == "my_repo/app/main.py"


class TestSecurityScanBinaryDiscovery:
    def test_find_binary_searches_homebrew_dirs(self, tmp_path):
        brew_bin = tmp_path / "homebrew" / "bin"
        brew_bin.mkdir(parents=True)
        fake_tool = brew_bin / ("fake_scanner.exe" if os.name == "nt" else "fake_scanner")
        fake_tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_tool.chmod(0o755)

        with patch("app.services.pipeline.security_scan.STANDARD_POSIX_BIN_DIRS", (brew_bin,)):
            with patch("shutil.which", return_value=None):
                found = _find_binary("fake_scanner")
                assert found == str(fake_tool)


class TestWebhookRepoCaseInsensitivity:
    def test_db_query_case_insensitivity(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        db = Session()

        webhook = RepoWebhook(
            repo="AcmeCorp/AwesomeProject",
            encrypted_secret=security.encrypt_token("test-secret"),
            owner_id=1,
            enabled=1,
        )
        db.add(webhook)
        db.commit()

        for candidate in ["AcmeCorp/AwesomeProject", "acmecorp/awesomeproject", "ACMECORP/AWESOMEPROJECT"]:
            row = db.query(RepoWebhook).filter(
                func.lower(RepoWebhook.repo) == candidate.lower(),
                RepoWebhook.enabled == 1,
            ).first()
            assert row is not None
            assert row.repo == "AcmeCorp/AwesomeProject"

        db.close()

    def test_webhook_endpoint_accepts_casing_variations(self, tmp_path):
        engine = create_engine(
            f"sqlite:///{tmp_path}/wh_casing.db", connect_args={"check_same_thread": False}
        )
        Base.metadata.create_all(bind=engine)
        TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

        def override():
            s = TestSession()
            try:
                yield s
            finally:
                s.close()

        main.app.dependency_overrides[get_db] = override
        secret = "supersecret123"

        with TestClient(main.app) as client:
            client.post(
                "/auth/signup", json={"email": "casing@test.com", "password": "password123"}
            )
            db = TestSession()
            user = db.query(models.User).filter(models.User.email == "casing@test.com").one()
            # Stored with mixed case
            db.add(models.RepoWebhook(
                repo="MyOrg/MyRepo",
                encrypted_secret=security.encrypt_token(secret),
                enabled=1,
                owner_id=user.id,
            ))
            db.commit()
            db.close()

            # GitHub payload with all-lowercase repository full_name
            payload = {
                "action": "closed",
                "repository": {"full_name": "myorg/myrepo"},
                "pull_request": {
                    "number": 10,
                    "merged": True,
                    "draft": False,
                    "head": {"sha": "sha123"},
                },
            }
            body = json.dumps(payload).encode()
            signature = "sha256=" + hmac.new(
                secret.encode(), body, hashlib.sha256
            ).hexdigest()

            response = client.post(
                "/webhooks/github",
                content=body,
                headers={
                    "X-GitHub-Event": "pull_request",
                    "X-Hub-Signature-256": signature,
                    "Content-Type": "application/json",
                },
            )

        main.app.dependency_overrides.clear()
        assert response.status_code == 202
        assert "job_id" in response.json()


class TestOpenCodeCommandSyntax:
    def test_opencode_driver_build_command_3x_syntax(self, tmp_path):
        driver = OpenCodeDriver()
        prompt = tmp_path / ".prompt.md"
        prompt.write_text("Implement feature", encoding="utf-8")
        workspace = tmp_path / "work"
        workspace.mkdir()

        cmd = driver.build_command(prompt, workspace)
        assert cmd[0] == "opencode"
        assert cmd[1] == "run"
        assert "--dir" in cmd
        dir_idx = cmd.index("--dir")
        assert cmd[dir_idx + 1] == str(workspace)
        assert "--auto" in cmd
        assert "-f" in cmd
        f_idx = cmd.index("-f")
        assert cmd[f_idx + 1] == str(prompt)
