"""
What the agent writes when it should not write code yet.

Questions about the ticket, or a split of work too large for one review. Each is
a file beside the code, read after the run and never committed.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

QUESTIONS = ".locus-questions.md"
SPLIT = ".locus-split.json"

LONGEST = 4000
MOST_PARTS = 6


class BadSplit(ValueError):
    """A split that cannot be used."""


class Part(BaseModel):
    """One piece of a larger task."""

    repo: str  # "owner/name"
    title: str
    body: str = ""
    # The places in the list of the parts that have to be merged first.
    after: list[int] = Field(default_factory=list)


def parse_split(text: str, repos: list[str]) -> list[Part]:
    """
    Only repositories Locus watches: an issue is opened in each, and nobody
    picks up the others.
    """
    try:
        raw = json.loads(text)
        if not isinstance(raw, list):
            raise ValueError("not a list")
        parts = [Part.model_validate(item) for item in raw]
    except (ValueError, ValidationError) as exc:
        raise BadSplit(
            f"The agent wanted to split this, and its list does not read: {exc}"
        ) from None

    if not 2 <= len(parts) <= MOST_PARTS:
        raise BadSplit(
            f"The agent split this into {len(parts)} parts. It can be 2 to {MOST_PARTS}"
        )

    known = {repo.lower(): repo for repo in repos}
    for at, part in enumerate(parts):
        repo = known.get(part.repo.strip().lower())
        if repo is None:
            raise BadSplit(
                f"The agent put a part in {part.repo}, which Locus does not watch"
            )
        part.repo = repo
        part.title = part.title.strip()[:200]
        part.body = part.body.strip()[:LONGEST]
        if not part.title:
            raise BadSplit("The agent left a part without a title")
        # Only on earlier ones, so that two can never wait for each other.
        if any(before < 0 or before >= at for before in part.after):
            raise BadSplit("The agent made a part wait for one that comes after it")

    return parts


def _read(path: Path) -> str | None:
    """Take one note, and remove the file."""
    try:
        # A link could point anywhere on the machine, and this text is posted.
        plain = stat.S_ISREG(os.lstat(path).st_mode)
        text = path.read_text(encoding="utf-8", errors="replace") if plain else None
    except OSError:
        return None
    try:
        path.unlink()
    except OSError:
        pass
    return text if text and text.strip() else None


def take(folder: Path, repos: list[str]) -> tuple[str | None, list[Part] | None]:
    """
    (questions, split) as the agent left them. Both files are removed either way.

    With no repositories to split over, a split was not asked for and is ignored.
    Raises `BadSplit` for one that was asked for and cannot be used.
    """
    questions = _read(folder / QUESTIONS)
    split = _read(folder / SPLIT)
    if split is not None and repos:
        return None, parse_split(split, repos)
    return (questions.strip()[:LONGEST] if questions else None), None
