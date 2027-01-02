"""
Where a work item stands, in three short sentences: what is going on, whose
move it is, and what comes next.

Worked out from what is known and never written by a model, so it cannot be
wrong in the way a model is. `for_others` is the version a colleague who asks in
Slack gets: nothing about the agent, the setup or why something went wrong.
"""

from __future__ import annotations

from app import schemas

_Stage = schemas.TaskStage
_Kind = schemas.WorklistKind

AGENT = "The coding agent"
DEVOPS = "The DevOps team"
OPEN_STATES = {
    schemas.ReviewState.awaiting_review,
    schemas.ReviewState.changes_requested,
    schemas.ReviewState.approved,
}


def _say(now: str, who: str, then: str) -> schemas.TaskSummary:
    return schemas.TaskSummary(
        now=now, waiting_for=who, next=then, needs_you=who == "You"
    )


def _current(card: schemas.TaskCard) -> schemas.TaskPullRequest | None:
    open_ones = [p for p in card.pull_requests if p.review_state in OPEN_STATES]
    return (open_ones or card.pull_requests or [None])[-1]


def _item(card: schemas.TaskCard, kind: _Kind) -> schemas.WorklistItem | None:
    return next((i for i in card.items if i.kind is kind), None)


def _deploying(card: schemas.TaskCard, release: schemas.TaskRelease) -> schemas.TaskSummary:
    why = f" {release.detail[:300]}" if release.detail else ""
    place = release.environment
    again = "Read why below. Ask DevOps to try again, or have the code fixed first."
    stopped = _item(card, _Kind.deploy_stopped)

    if release.state == "live":
        if release.verified:
            return _say(f"It is live in {place}. GitHub confirms it.", "Nobody", "Nothing is left to do.")
        return _say(
            "The DevOps team says it is live. GitHub does not show it.",
            "Nobody", "Nothing, unless you want to check it yourself.",
        )
    if release.state == "failed" and stopped and not stopped.blocked_on_you:
        return _say(
            f"The deployment to {place} failed.{why}", AGENT,
            "It looks for the cause and opens a pull request with the fix.",
        )
    if release.state == "blocked":
        return _say(f"The DevOps team says it is blocked.{why}", "You", again)
    if release.state == "failed":
        return _say(f"The deployment to {place} failed.{why}", "You", again)
    if release.state == "rolled_back":
        return _say(
            f"It was live, and {place} now runs a version without it.",
            "You", "Find out why it was taken back.",
        )
    if release.step == "staging":
        return _say(
            f"It is merged and on its way to {place}.", DEVOPS,
            "The testers are asked as soon as it is there.",
        )
    return _say(
        "It is tested and waiting to be deployed.", DEVOPS,
        "They deploy it, and Locus checks that production has it.",
    )


def summarize(
    card: schemas.TaskCard, *, has_driver: bool, auto_start: bool
) -> schemas.TaskSummary:
    """
    Args:
        has_driver: Whether a coding tool is chosen. Without one the agent
            cannot start, whatever the mode says, and that is then the
            person's move.
        auto_start: Whether assigned work starts without a click.
    """
    if card.release:
        return _deploying(card, card.release)
    if card.stage is _Stage.done:
        return _say("This is finished.", "Nobody", "Nothing is left to do.")

    if card.inquiry:
        if card.inquiry.parts:
            return _say(
                f"The agent wants to split this into {len(card.inquiry.parts)} smaller tasks.",
                "You", "Look at the parts below, then agree or have it written as one.",
            )
        return _say(
            "The agent has a question before it writes this.", "You",
            "Answer it below, on the issue, or in Slack.",
        )
    if card.parts:
        done = sum(p.finished for p in card.parts)
        return _say(
            f"This was split into {len(card.parts)} tasks, and {done} of them are finished.",
            AGENT, "It closes by itself when every part is finished.",
        )

    agent = card.authoring_mode is schemas.AuthoringMode.autonomous and not card.handed_back
    current = _current(card)
    name = f"#{current.pr_number}" if current else "the pull request"

    def agents(now: str, then: str) -> schemas.TaskSummary:
        if has_driver:
            return _say(now, AGENT, then)
        return _say(now, "You", "Choose a coding tool in Settings, so that the agent can start.")

    if card.authoring_active:
        is_open = current is not None and current.review_state in OPEN_STATES
        return _say(
            f"The agent is writing the code. This is try {max(card.authoring_attempts, 1)}.",
            AGENT,
            f"It pushes the change to {name} for another review." if is_open
            else "It opens a pull request for review.",
        )
    if card.handed_back:
        return _say(
            f"The agent stopped and gave this back to you: {card.handed_back_reason or 'no reason was kept'}",
            "You", "Read why below. Then hand it to the agent again, or finish it yourself.",
        )
    if stuck := _item(card, _Kind.stuck):
        return _say(
            f"{stuck.headline}.", "You",
            "Look at it below and repair it, or give the agent a note and start it again.",
        )
    if rejected := _item(card, _Kind.qa_rejected):
        now = f"The testers say {rejected.repo}#{rejected.pr_number} does not work."
        if not rejected.blocked_on_you:
            return agents(now, "It writes a fix and opens a new pull request.")
        if agent:
            return agents(now, "Start the agent below to have it write a fix.")
        return _say(now, "You", "Fix it yourself, or hand it to the agent.")

    stage = card.stage
    if stage in (_Stage.assigned, _Stage.authoring):
        if not agent:
            return _say("Nobody has started on this.", "You", "Hand it to the agent, or write it yourself.")
        if card.authoring_attempts:
            return _say(
                "The agent's last try opened no pull request.", "You",
                "Read why below. Add a note if it needs to know something, then start it again.",
            )
        if auto_start or not has_driver:
            return agents(
                "The agent has not started yet.",
                "It starts by itself. Locus starts one task every few minutes.",
            )
        return _say("The agent has not started yet.", "You", "Start it below.")
    if stage is _Stage.branch_created:
        return _say("There is a branch and no pull request yet.", "You", "Open a pull request when it is ready.")
    if stage is _Stage.in_progress:
        return _say(
            f"{name} is open, and Locus is reading it.", "Locus",
            "It checks the code and then asks for a review.",
        )
    reviewer = current.last_reviewer if current else None
    if stage in (_Stage.analyzed, _Stage.in_review):
        return _say(
            f"{name} is waiting for a review.", f"@{reviewer}" if reviewer else "A reviewer",
            "They approve it or ask for changes.",
        )
    if stage is _Stage.changes_requested:
        now = f"{f'@{reviewer}' if reviewer else 'The reviewer'} asked for changes to {name}."
        asked = _item(card, _Kind.changes_requested)
        if asked is not None and not asked.blocked_on_you:
            return agents(now, f"It makes the changes and pushes them to {name}.")
        if agent:
            return agents(now, "Start the agent below to have it make them.")
        return _say(now, "You", "Make the changes, or hand it to the agent.")
    if stage is _Stage.approved:
        return _say(
            f"{name} is approved and not merged.", "You",
            "Merge it on GitHub, or let Locus merge it once the checks pass.",
        )
    if stage in (_Stage.merged, _Stage.staging):
        return _say(f"{name} is merged.", "Locus", "The testers are asked to try it.")
    return _say("The testers are trying it.", "The testers", "They say whether it works.")


def for_others(card: schemas.TaskCard) -> str:
    """One phrase for a colleague: what they could have found on GitHub."""
    release = card.release
    if release:
        if release.state == "live":
            return f"Live in {release.environment}" if release.verified else "Reported as live by the DevOps team"
        if release.step == "staging":
            return (
                "Merged, and on its way to staging" if release.state == "waiting"
                else "Merged, and staging does not have it yet"
            )
        return {
            "waiting": "Tested, and waiting to be deployed",
            "blocked": "Tested, and the deployment is blocked",
            "failed": "Tested, and the deployment failed",
            "rolled_back": "Taken back out of production",
        }[release.state]
    if card.inquiry and not card.inquiry.parts:
        return "Waiting for an answer to a question"
    if card.authoring_active:
        return "Being written now"
    if _item(card, _Kind.qa_rejected):
        return "The testers found a problem, and it is being fixed"
    current = _current(card)
    who = f"@{current.last_reviewer}" if current and current.last_reviewer else "a reviewer"
    return {
        _Stage.assigned: "Assigned, and not started",
        _Stage.authoring: "Being worked on",
        _Stage.branch_created: "Being worked on",
        _Stage.in_progress: "The pull request is open",
        _Stage.analyzed: f"Waiting for {who} to review it",
        _Stage.in_review: f"Waiting for {who} to review it",
        _Stage.changes_requested: f"{who} asked for changes, which are being made",
        _Stage.approved: "Approved, and not merged yet",
        _Stage.merged: "Merged",
        _Stage.staging: "Merged",
        _Stage.testing: "With the testers",
        _Stage.done: "Tested and signed off",
        _Stage.deploying: "Waiting to be deployed",
        _Stage.live: "Live in production",
    }[card.stage]
