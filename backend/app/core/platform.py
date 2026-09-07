"""
Cross-platform environment and path normalization.

Specifically addresses macOS (Darwin) quirks:
1. PATH missing Homebrew (/opt/homebrew/bin, /usr/local/bin) and user tool
   directories (~/.local/bin, ~/.cargo/bin, ~/.bun/bin) in non-login shells.
2. /var and /tmp being symlinks to /private/var and /private/tmp.
3. Windows drive-letter paths (e.g. E:\\...) configured in .env being carried over
   to a Mac or Linux machine.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

# Common directories where tools (semgrep, gitleaks, opencode, uv, bun, etc.)
# are installed on macOS and Unix systems, which are often absent from PATH in
# GUI apps, process managers, or non-login shells.
STANDARD_POSIX_BIN_DIRS = (
    Path("/opt/homebrew/bin"),
    Path("/opt/homebrew/sbin"),
    Path("/usr/local/bin"),
    Path("/usr/local/sbin"),
    Path.home() / ".local" / "bin",
    Path.home() / ".cargo" / "bin",
    Path.home() / ".bun" / "bin",
)


def ensure_platform_paths(force_posix: bool = False) -> None:
    """
    Ensure standard tool directories exist in os.environ['PATH'].

    On macOS (especially Apple Silicon), Homebrew installs into /opt/homebrew/bin.
    When processes are spawned without an interactive shell profile (e.g. uvicorn,
    dev runners, desktop applications), PATH defaults to /usr/bin:/bin:/usr/sbin:/sbin.
    This injects the standard directories so tools like semgrep, gitleaks, git,
    opencode, claude, codex, and uv are discoverable via shutil.which and subprocesses.
    """
    if os.name == "nt" and not force_posix:
        return

    sep = ":" if (os.name != "nt" or force_posix) else os.pathsep
    current_path = os.environ.get("PATH", "")
    existing_parts = [p for p in current_path.split(sep) if p]
    existing_set = set(existing_parts)

    to_add = [
        str(p)
        for p in STANDARD_POSIX_BIN_DIRS
        if str(p) not in existing_set and Path(p).is_dir()
    ]

    if to_add:
        os.environ["PATH"] = sep.join(to_add + existing_parts)


def is_windows_path(path_str: str) -> bool:
    """
    Check if a string represents a Windows drive path (e.g. 'E:\\path' or 'C:/path').
    """
    cleaned = (path_str or "").strip().strip("\"'")
    return bool(re.match(r"^[a-zA-Z]:[\\/]", cleaned))


def safe_workspace_root(
    configured: str | None = None, is_posix: bool | None = None
) -> Path:
    """
    Resolve the workspace root, handling Windows paths on POSIX and macOS symlinks.

    On macOS, tempfile.gettempdir() returns /var/folders/..., where /var is a
    symlink to /private/var. Resolving it ensures canonical paths everywhere.
    If a Windows path like 'E:\\locus-workspaces' is configured in .env and run
    on macOS/Linux, it is ignored in favor of the resolved system temp directory.
    """
    if is_posix is None:
        is_posix = os.name != "nt"
    if configured is None:
        configured = os.getenv("LOCUS_WORKSPACE_ROOT")

    raw = (configured or "").strip().strip("\"'")
    if raw:
        if is_posix and is_windows_path(raw):
            # Invalid drive path on POSIX: fall back to tempdir.
            return Path(tempfile.gettempdir()).resolve() / "locus-workspaces"
        return Path(raw).expanduser().resolve()

    return Path(tempfile.gettempdir()).resolve() / "locus-workspaces"


def safe_code_root(
    configured: str | None = None, is_posix: bool | None = None
) -> Path | None:
    """
    Resolve the code root, ignoring Windows drive paths when on POSIX.
    """
    if is_posix is None:
        is_posix = os.name != "nt"
    if configured is None:
        configured = os.getenv("LOCUS_CODE_ROOT")

    raw = (configured or "").strip().strip("\"'")
    if not raw:
        return None

    if is_posix and is_windows_path(raw):
        return None

    p = Path(raw).expanduser().resolve()
    return p if p.exists() else None
