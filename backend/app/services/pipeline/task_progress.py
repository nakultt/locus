"""
Where a work item stands beyond its reviews: what the agent asked, the parts it
was split into, and its way to staging and production.

Only reads. The board builds dozens of cards, so everything here is loaded once
for an account and looked up per card.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app import models, schemas

FINISHED_STATUSES = {"closed", "done", "resolved", "released"}


def same(a: str | None, b: str | None) -> bool:
    """GitHub's names have no case, and the one typed in settings may differ."""
    return bool(a) and bool(b) and a.lower() == b.lower()


def is_finished(status: str | None) -> bool:
    return (status or "").strip().lower() in FINISHED_STATUSES


def newest_releases(db: Session, owner_id: int) -> list[models.Release]:
    """
    The newest release of each work item, oldest first.

    An earlier attempt at the same work is history once a later one is on its
    way, and staging is history once the change goes to production.
    """
    newest: dict[str, models.Release] = {}
    for row in (
        db.query(models.Release)
        .filter(models.Release.owner_id == owner_id)
        .order_by(models.Release.id)
        .all()
    ):
        key = (row.ticket_key or f"{row.repo}#{row.pr_number}").lower()
        newest.pop(key, None)
        newest[key] = row
    return list(newest.values())


def part_finished(
    part: models.TaskPart,
    statuses: dict[str, str | None],
    releases: list[models.Release],
) -> bool:
    """Its issue is closed, and the change is where it has to go."""
    if not part.ticket_key:
        return False
    on_its_way = any(
        same(r.ticket_key, part.ticket_key)
        and not (r.step == "production" and r.state == "live")
        for r in releases
    )
    return is_finished(statuses.get(part.ticket_key.lower())) and not on_its_way


@dataclass
class Progress:
    """One account's releases, open inquiries and parts."""

    releases: list[models.Release] = field(default_factory=list)
    inquiries: list[models.AgentInquiry] = field(default_factory=list)
    parts: list[models.TaskPart] = field(default_factory=list)
    statuses: dict[str, str | None] = field(default_factory=dict)

    @classmethod
    def load(cls, db: Session, owner_id: int) -> Progress:
        parts = (
            db.query(models.TaskPart)
            .filter(models.TaskPart.owner_id == owner_id)
            .order_by(models.TaskPart.parent_key, models.TaskPart.position)
            .all()
        )
        statuses = {
            row.ticket_key.lower(): row.status
            for row in db.query(
                models.TrackedTask.ticket_key, models.TrackedTask.status
            ).filter(models.TrackedTask.owner_id == owner_id)
        } if parts else {}
        return cls(
            releases=newest_releases(db, owner_id),
            inquiries=(
                db.query(models.AgentInquiry)
                .filter(
                    models.AgentInquiry.owner_id == owner_id,
                    models.AgentInquiry.answered_at.is_(None),
                )
                .order_by(models.AgentInquiry.id)
                .all()
            ),
            parts=parts,
            statuses=statuses,
        )

    def release(
        self, key: str, idents: set[tuple[str, int]]
    ) -> models.Release | None:
        wanted = {(repo.lower(), number) for repo, number in idents}
        return next(
            (
                r for r in reversed(self.releases)
                if same(r.ticket_key, key)
                or (r.repo.lower(), r.pr_number) in wanted
            ),
            None,
        )

    def inquiry(self, key: str) -> schemas.AgentInquiry | None:
        row = next((i for i in self.inquiries if same(i.ticket_key, key)), None)
        if row is None:
            return None
        return schemas.AgentInquiry(
            id=row.id, body=row.body or "",
            parts=json.loads(row.parts_json or "[]"), at=row.at,
        )

    def part_lines(self, key: str) -> list[schemas.TaskPartLine]:
        return [
            schemas.TaskPartLine(
                task_key=p.ticket_key, repo=p.repo, title=p.title,
                finished=part_finished(p, self.statuses, self.releases),
            )
            for p in self.parts if same(p.parent_key, key)
        ]

    def part_of(self, key: str) -> str | None:
        return next(
            (p.parent_key for p in self.parts if same(p.ticket_key, key)), None
        )


def release_view(row: models.Release | None) -> schemas.TaskRelease | None:
    if row is None:
        return None
    return schemas.TaskRelease(
        step=row.step, environment=row.environment, state=row.state,
        verified=bool(row.verified), asked=row.asked_at is not None,
        who=row.who, detail=row.detail, link=row.link, changed_at=row.changed_at,
    )
