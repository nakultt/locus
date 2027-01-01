"""
Listing folders on the machine Locus runs on, so a path can be picked.

The source root and the workspace root are paths on this machine, and a
browser's own folder picker never tells the page where the chosen folder is. So
the listing happens here and the browser only draws it.

Folder names only: no files, no contents, nothing created. Picking a folder is
another way to fill in the same setting, so everything `workspace` checks about
a path is still checked when it is used, and a path typed by hand still works.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

# A folder with more children than this is not one anybody scrolls through.
MAX_FOLDERS = 1000


class FolderError(ValueError):
    """A path that cannot be listed, worded for the person who picked it."""


@dataclass(frozen=True)
class Folder:
    name: str
    path: str


@dataclass(frozen=True)
class Listing:
    path: str
    # None at the top of a drive, where there is nothing above to go to.
    parent: str | None
    folders: list[Folder]
    # Where else to start from: home, and each drive on Windows.
    roots: list[Folder]
    truncated: bool


def _roots() -> list[Folder]:
    home = os.path.expanduser("~")
    if os.name == "nt":
        # Probed by letter because `os.listdrives` needs Python 3.12 and this
        # supports 3.11.
        drives = [
            f"{letter}:\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            if os.path.exists(f"{letter}:\\")
        ]
    else:
        drives = ["/"]
    return [Folder("Home", home), *(Folder(d, d) for d in drives)]


def _is_hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    attributes = getattr(
        entry.stat(follow_symlinks=False), "st_file_attributes", 0
    )
    return bool(
        attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)
    )


def _locate(raw: str | None) -> Path:
    """The folder a request names, refused before it touches the disk."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return Path(os.path.expanduser("~"))

    # `\\host\share`, in any mix of slashes. Opening one makes Windows sign in
    # to that host, which hands the machine's credentials to whoever named it.
    if cleaned[:2].replace("\\", "/") == "//":
        raise FolderError("Network paths cannot be browsed. Type the path instead.")
    if "\x00" in cleaned:
        raise FolderError("That is not a valid path.")

    path = Path(cleaned).expanduser()
    if not path.is_absolute():
        raise FolderError(f"{cleaned} is not a full path.")
    return Path(os.path.normpath(path))


def browse(raw: str | None) -> Listing:
    """List the folders inside `raw`, or inside the home folder when blank."""
    path = _locate(raw)

    found: list[Folder] = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_dir() and not _is_hidden(entry):
                        found.append(Folder(entry.name, entry.path))
                except OSError:
                    # One unreadable child must not hide its siblings.
                    continue
    except FileNotFoundError:
        raise FolderError(f"{path} does not exist.") from None
    except NotADirectoryError:
        raise FolderError(f"{path} is not a folder.") from None
    except PermissionError:
        raise FolderError(f"Locus cannot read {path}.") from None
    except OSError as e:
        raise FolderError(f"Could not open {path}: {e.strerror or e}") from None

    found.sort(key=lambda folder: folder.name.casefold())
    return Listing(
        path=str(path),
        parent=None if path.parent == path else str(path.parent),
        folders=found[:MAX_FOLDERS],
        roots=_roots(),
        truncated=len(found) > MAX_FOLDERS,
    )
