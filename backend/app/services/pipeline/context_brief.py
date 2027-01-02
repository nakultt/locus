"""
The accumulated context for one piece of work, as a single document.

Every model call used to receive context gathered fresh and scattered across
several arguments. This assembles what is already stored -- the message log,
the review history, the current findings -- into one ordered narrative.

**Rendered on demand, never stored.** The obvious alternative is to keep a
markdown file per task and update it as things arrive, but a file has no
transactions, and three things already write per-PR state concurrently: the
job worker, the Gmail poller, and the auto-merge sweeper. It is also not
queryable, and it breaks under the multi-instance deployment this needs
anyway. Rendering from the tables keeps one source of truth and costs nothing
to keep correct.

What a brief says now comes from `task_record`, the record of the work item.
This keeps the entry points its callers use, and adds the current findings.

The useful consequence of rendering rather than storing: the *volatile* half
of the context is automatically current and the *stable* half is automatically
whatever the log holds, with no cache logic in this module at all. Caching
belongs to the gathering step; this only reads.
"""

from sqlalchemy.orm import Session

from app import schemas
from app.services.pipeline import task_record

# Per section, so one noisy PR cannot produce a brief that will not fit a
# context window.
MAX_ITEMS_PER_SECTION = task_record.ITEMS


def build(
    db: Session,
    *,
    owner_id: int,
    repo: str,
    pr_number: int,
    ticket_key: str | None = None,
    analysis: schemas.PRAnalysisResult | None = None,
) -> str:
    """
    The brief the coding agent is given for one pull request.

    Args:
        ticket_key: When given, discussion and issue context is drawn from the
            whole work item rather than this pull request alone -- so the
            second PR on a ticket opens with the first one's history, including
            the QA rejection that caused it to exist.
        analysis: The *current* run's findings. Passed in rather than read from
            storage because findings are derived from the diff, and the diff
            is what changed. Reading a stored result here would be exactly the
            mistake this design exists to avoid.

    Returns:
        Markdown. Empty sections are omitted rather than rendered as "none",
        so absence is visible as absence.
    """
    lines = [task_record.brief(
        db, owner_id=owner_id, repo=repo, pr_number=pr_number,
        ticket_key=ticket_key, reader=task_record.Reader.agent,
    )]

    # --- Findings: always this run's, never a stored one -------------------
    if analysis and (analysis.confirmed_findings or analysis.review_findings):
        lines.append("\n## Current findings")
        for finding in analysis.confirmed_findings[:MAX_ITEMS_PER_SECTION]:
            lines.append(
                f"- CONFIRMED {finding.severity.value}: {finding.title} "
                f"({finding.file_path})"
            )
        for finding in analysis.review_findings[:MAX_ITEMS_PER_SECTION]:
            lines.append(
                f"- {finding.priority.value.upper()}: {finding.title} "
                f"({finding.file_path})"
            )

    return "\n".join(lines).strip()


def requirement_context(
    db: Session,
    *,
    owner_id: int,
    repo: str,
    pr_number: int,
    ticket_key: str | None = None,
) -> str:
    """
    Just the stable half: requirement, discussion, and what reviewers asked.

    This is what `run_code_review` needs -- "does this change do what the team
    agreed" -- and it deliberately excludes findings, which are derived from
    the very diff being reviewed. Feeding a reviewer its own previous output
    invites it to agree with itself.
    """
    return task_record.brief(
        db, owner_id=owner_id, repo=repo, pr_number=pr_number,
        ticket_key=ticket_key, reader=task_record.Reader.reviewer,
    ).strip()
