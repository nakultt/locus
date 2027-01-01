"""
Browsing for a folder instead of typing its path.

A browser's own picker never tells a page where the folder is, and the backend
needs exactly that, so the backend does the listing. It reads folder names and
nothing else, and only for somebody signed in.
"""

import os

import pytest

from app.services.authoring import agent_runtime, folders, workspace
from tests.test_auth_enforcement import app_client, register  # noqa: F401


@pytest.fixture
def tree(tmp_path):
    for name in ("beta", "Alpha", ".hidden"):
        (tmp_path / name).mkdir()
    (tmp_path / "notes.txt").write_text("secret")
    return tmp_path


class TestListing:
    def test_it_lists_folders_by_name_and_nothing_else(self, tree):
        listing = folders.browse(str(tree))

        assert [f.name for f in listing.folders] == ["Alpha", "beta"]
        assert listing.folders[0].path == str(tree / "Alpha")

    def test_it_says_where_it_is_and_what_is_above(self, tree):
        listing = folders.browse(str(tree / "Alpha"))

        assert listing.path == str(tree / "Alpha")
        assert listing.parent == str(tree)

    def test_the_top_has_nothing_above_it(self, tree):
        assert folders.browse(tree.anchor).parent is None

    def test_it_starts_at_home_with_the_roots_to_jump_to(self):
        listing = folders.browse(None)

        assert listing.path == os.path.expanduser("~")
        assert os.path.splitdrive(listing.path)[0].upper() in {
            os.path.splitdrive(r.path)[0].upper() for r in listing.roots
        }

    def test_a_very_full_folder_is_cut_short_and_says_so(self, tree, monkeypatch):
        monkeypatch.setattr(folders, "MAX_FOLDERS", 1)

        listing = folders.browse(str(tree))

        assert len(listing.folders) == 1
        assert listing.truncated is True


class TestRefusals:
    def test_a_missing_folder_is_named(self, tree):
        with pytest.raises(folders.FolderError, match="does not exist"):
            folders.browse(str(tree / "nope"))

    def test_a_file_is_not_a_folder(self, tree):
        with pytest.raises(folders.FolderError, match="not a folder"):
            folders.browse(str(tree / "notes.txt"))

    @pytest.mark.parametrize("path", ["Github", "../Github", "."])
    def test_a_relative_path_is_refused(self, path):
        """It would resolve against Locus's own working directory."""
        with pytest.raises(folders.FolderError, match="full path"):
            folders.browse(path)

    @pytest.mark.parametrize(
        "path", ["\\\\host\\share", "//host/share", "\\\\?\\C:\\", "\\/host/share"]
    )
    def test_a_network_path_is_refused_without_being_touched(
        self, path, monkeypatch
    ):
        """
        Opening one makes Windows sign in to a host the caller chose, which
        hands that host the machine's credentials.
        """
        def touched(*args, **kwargs):
            raise AssertionError("the path reached the filesystem")

        for name in ("scandir", "stat", "lstat"):
            monkeypatch.setattr(folders.os, name, touched)
        with pytest.raises(folders.FolderError, match="[Nn]etwork"):
            folders.browse(path)

    def test_an_unreadable_folder_is_an_answer_not_a_crash(self, tree, monkeypatch):
        def denied(*args, **kwargs):
            raise PermissionError(13, "Access is denied")

        monkeypatch.setattr(folders.os, "scandir", denied)
        with pytest.raises(folders.FolderError, match="cannot read"):
            folders.browse(str(tree))

    def test_a_null_byte_is_refused(self, tree):
        with pytest.raises(folders.FolderError):
            folders.browse(f"{tree}\x00")


class TestEndpoint:
    def test_it_needs_a_signed_in_user(self, app_client, tree):  # noqa: F811
        response = app_client.get(
            "/api/settings/folders", params={"path": str(tree)}
        )

        assert response.status_code in (401, 403)

    def test_it_returns_the_listing(self, app_client, tree):  # noqa: F811
        response = app_client.get(
            "/api/settings/folders", params={"path": str(tree)},
            headers=register(app_client, "folders@example.com"),
        )

        assert response.status_code == 200
        assert [f["name"] for f in response.json()["folders"]] == ["Alpha", "beta"]

    def test_a_refusal_carries_its_reason(self, app_client, tree):  # noqa: F811
        response = app_client.get(
            "/api/settings/folders", params={"path": str(tree / "nope")},
            headers=register(app_client, "folders2@example.com"),
        )

        assert response.status_code == 400
        assert "does not exist" in response.json()["detail"]


def test_a_picked_folder_still_goes_through_the_workspace_checks(monkeypatch):
    """
    Picking is another way to fill in the same setting. The folder holding
    Locus is the one most people will pick, and is fine as a source root; it is
    authoring Locus itself that has to stay refused.
    """
    locus = workspace.locus_root()
    picked = folders.browse(str(locus.parent)).path
    monkeypatch.setattr(agent_runtime, "code_root", lambda: picked)

    with pytest.raises(workspace.WorkspaceError, match="Locus's own tree"):
        workspace.resolve_source(f"acme/{locus.name}", None)
