"""
Pydantic Schemas
Request/Response validation models
"""

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# ============== User Schemas ==============

class UserCreate(BaseModel):
    """Schema for user registration."""
    email: EmailStr
    password: str = Field(..., min_length=6, description="Password must be at least 6 characters")
    name: str | None = Field(None, description="User's display name")
    timezone: str | None = Field(
        None,
        description="IANA timezone, e.g. Asia/Kolkata. Defaults to Asia/Kolkata.",
    )


class UserUpdate(BaseModel):
    """Schema for updating user details."""
    email: EmailStr | None = None
    password: str | None = Field(None, min_length=6, description="New password")
    name: str | None = None
    timezone: str | None = None


class UserResponse(BaseModel):
    """Schema for user response (excludes password)."""
    id: int
    email: str
    name: str | None = None
    created_at: datetime | None = None
    timezone: str | None = None
    token: str | None = Field(None, description="JWT access token")

    model_config = ConfigDict(from_attributes=True)


class UserLogin(BaseModel):
    """Schema for user login."""
    email: EmailStr
    password: str
    remember_me: bool = Field(False, description="Keep user logged in for 30 days")


class LLMProviderOption(BaseModel):
    """One backend Locus can be pointed at, and whether it is ready to use."""
    id: str
    label: str
    is_local: bool
    active: bool
    api_key_env: str = Field("", description="Env var holding the key; empty for local")
    api_key_configured: bool
    fast_model: str
    smart_model: str
    default_base_url: str = Field(
        "", description="Endpoint used when none is configured; the form's placeholder"
    )
    needs_key: bool = Field(
        False, description="Whether choosing this provider needs a key"
    )


class LLMStatus(BaseModel):
    """Status of the configured model backend."""
    available: bool = Field(..., description="Whether the backend can serve a request")
    message: str = Field(..., description="Human-readable status or remediation hint")
    provider: str | None = None
    is_local: bool = True
    base_url: str | None = None
    fast_model: str | None = None
    smart_model: str | None = None
    api_key_env: str | None = Field(
        None, description="Env var the key is read from; null for the local backend"
    )
    api_key_configured: bool = Field(
        True, description="Whether a key is set. The key itself is never returned."
    )
    providers: list[LLMProviderOption] = Field(default_factory=list)
    source: str = Field(
        "environment",
        description="Where the active settings came from: 'settings' or 'environment'",
    )


class LLMConfigOut(BaseModel):
    """
    A user's saved model backend settings.

    The key is never returned -- only whether one is stored. Everything else
    is echoed back exactly as saved, including the blanks, because a blank
    means "inherit the deployment default" and rendering a resolved value in
    its place would make the next save pin it.
    """
    provider: str | None = None
    base_url: str | None = None
    fast_model: str | None = None
    smart_model: str | None = None
    timeout_seconds: float | None = None
    api_key_configured: bool = False
    configured: bool = Field(
        False, description="Whether the user has saved settings at all"
    )
    providers: list[LLMProviderOption] = Field(default_factory=list)


class LLMConfigUpdate(BaseModel):
    """
    New model backend settings.

    `api_key` omitted leaves the stored key untouched; an explicit empty
    string clears it. The two have to be distinguishable because no endpoint
    returns the key, so a form that always submitted its (empty) field would
    erase the key every time somebody changed a model id -- invisibly, until
    the next analysis failed with a 401.
    """
    provider: str | None = Field(
        None, description="local | openai | anthropic | gemini | opencode | bedrock"
    )
    base_url: str | None = Field(
        None, description="OpenAI-compatible endpoint; blank inherits the default"
    )
    fast_model: str | None = None
    smart_model: str | None = None
    timeout_seconds: float | None = Field(
        None, gt=0, le=3600, description="Per-request timeout in seconds"
    )
    api_key: str | None = Field(
        None, description="Omit to keep the stored key; empty string clears it"
    )


# ============== Integration Schemas ==============

class IntegrationCreate(BaseModel):
    """Schema for connecting a new integration."""
    service_name: str = Field(
        ...,
        description="Service name: jira, gmail, calendar, slack, notion"
    )
    api_key: str | None = Field(None, description="API key for simple auth")
    credentials: dict[str, Any] | None = Field(
        None,
        description="OAuth credentials or complex auth config"
    )


class IntegrationResponse(BaseModel):
    """Schema for integration response."""
    id: int
    service_name: str
    owner_id: int
    created_at: datetime | None = None
    is_connected: bool = True

    model_config = ConfigDict(from_attributes=True)


class IntegrationList(BaseModel):
    """Schema for listing user integrations."""
    integrations: list[IntegrationResponse]
    total: int


# ============== Chat Schemas ==============

class ChatRequest(BaseModel):
    """Schema for chat message request."""
    message: str = Field(..., min_length=1, description="User's natural language command")
    smart_mode: bool = Field(False, description="Use higher intelligence model when enabled")
    conversation_id: int | None = Field(None, description="Existing conversation ID, or None to create new")


class ActionResult(BaseModel):
    """Schema for individual action result."""
    service: str
    action: str
    success: bool
    result: Any | None = None
    error: str | None = None


class ChatResponse(BaseModel):
    """Schema for chat response."""
    message: str
    actions_taken: list[ActionResult] = []
    raw_response: str | None = None
    conversation_id: int | None = None


# ============== Streaming Task Schemas ==============

class TaskStatusEnum(str, Enum):
    """Status of a task in the execution plan."""
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"


class TaskUpdate(BaseModel):
    """Real-time update for a single task."""
    task_id: str
    service: str
    action: str
    description: str
    status: TaskStatusEnum
    tool_name: str | None = None
    result: str | None = None
    error: str | None = None
    depends_on: list[str] = []


class StreamEvent(BaseModel):
    """Server-Sent Event payload."""
    event_type: str  # "plan", "task_started", "task_completed", "task_failed", "complete", "error"
    data: Any


class TaskPlanResponse(BaseModel):
    """Initial plan response showing all extracted tasks."""
    tasks: list[TaskUpdate]
    total: int
    completed: int = 0
    failed: int = 0
    current_task_id: str | None = None


# ============== Conversation Schemas ==============

class ConversationCreate(BaseModel):
    """Schema for creating a new conversation."""
    title: str | None = Field("New Chat", description="Conversation title")


class ConversationResponse(BaseModel):
    """Schema for conversation response."""
    id: int
    title: str
    owner_id: int
    # Set when the conversation is about one work item.
    task_key: str | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ConversationList(BaseModel):
    """Schema for listing conversations."""
    conversations: list[ConversationResponse]
    total: int


class MessageResponse(BaseModel):
    """Schema for message response."""
    id: int
    conversation_id: int
    role: str
    content: str
    actions_taken: list[ActionResult] | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationUpdate(BaseModel):
    """Schema for updating conversation."""
    title: str


# ============== PR Context Agent Schemas ==============

class SecuritySeverity(str, Enum):
    """Severity of a security finding."""
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"


class FindingSource(str, Enum):
    """
    Where a finding came from.

    `semgrep` findings are deterministic rule matches and are reported as
    confirmed. `llm` findings are model-generated and reported as unverified;
    the two are never merged into one list, because a wrong "confirmed
    vulnerability" on someone's PR destroys trust in the tool.
    """
    semgrep = "semgrep"
    gitleaks = "gitleaks"
    llm = "llm"


class SuggestedFix(BaseModel):
    """
    Replacement code that would resolve a finding.

    Always model-generated, including on a Semgrep or Gitleaks finding. The
    scanner confirms the *problem* deterministically; nothing confirms the
    *fix*, so a suggestion attached to a confirmed finding does not inherit
    that confirmation and must never be rendered as though it did.

    `replacement` holds the literal lines that replace `start_line..end_line`
    in `file_path`, ready for GitHub's ```suggestion block -- which renders an
    "Apply" button, so the text has to be exactly what belongs in the file.
    Indentation is therefore significant and is preserved verbatim.

    A fix that cannot be expressed as a line-range replacement -- one spanning
    several files, or requiring a new import elsewhere -- sets `replacement`
    to None and explains itself in `explanation` instead. Rendering an
    incomplete suggestion behind an Apply button is worse than rendering
    prose, because one click commits it.
    """
    # None when the fix cannot be expressed as an in-place line replacement.
    replacement: str | None = None
    # The inclusive line range `replacement` substitutes for. Both required
    # for a suggestion block: GitHub anchors it to a range, and a wrong range
    # silently applies the fix to the wrong code.
    start_line: int | None = None
    end_line: int | None = None
    # Why this fixes it, and anything the replacement cannot carry -- a new
    # dependency, a migration, a change needed in another file.
    explanation: str = ""


class SecurityFinding(BaseModel):
    """A single security finding against a PR diff."""
    source: FindingSource
    severity: SecuritySeverity
    title: str
    file_path: str
    line: int | None = None
    description: str
    rule_id: str | None = None
    # Deliberately no `secret_value` field. Detected credentials are reported
    # by location only; echoing them into a PR comment widens the exposure.

    # The fix, as code. Model-generated even here: the scanner confirms the
    # problem, nothing confirms the fix. See `SuggestedFix`.
    suggested_fix: SuggestedFix | None = None


class ReviewPriority(str, Enum):
    """
    How much a review finding should block the merge.

    Kept separate from SecuritySeverity: a P1 is "do not merge this", which is
    a judgement about this change, not a CVSS-style severity rating.
    """
    p1 = "p1"  # Breaks something, or contradicts a stated requirement.
    p2 = "p2"  # Should be fixed, but does not block the merge.
    p3 = "p3"  # Style, naming, nits.


class ReviewFinding(BaseModel):
    """
    A non-security code review finding.

    Security issues go through SecurityFinding, which has a scanner backing it.
    These are model judgements about correctness, requirements, and quality --
    always reported as the reviewer's opinion, never as confirmed defects.
    """
    priority: ReviewPriority
    title: str
    file_path: str
    line: int | None = None
    description: str
    category: str = Field(
        "correctness",
        description="correctness, requirements, quality, or testing",
    )
    # Replacement code resolving this finding, when the model could express
    # one. Advisory like the finding itself.
    suggested_fix: SuggestedFix | None = None


class RelatedTicket(BaseModel):
    """A ticket linked to a PR."""
    key: str
    summary: str | None = None
    status: str | None = None
    assignee: str | None = None
    url: str | None = None
    source: str = Field("jira", description="jira or linear")
    description: str | None = Field(
        None,
        description=(
            "The ticket's own body -- the fullest statement of what the work "
            "is supposed to do, and the thing a reviewer or tester most needs "
            "when they were not in the conversation."
        ),
    )


class RelatedSlackThread(BaseModel):
    """A Slack thread linked to a PR."""
    channel: str
    permalink: str | None = None
    message_count: int = 0
    summary: str | None = None
    participants: list[str] = []


class LinkedIssue(BaseModel):
    """A GitHub issue this PR closes or mentions."""
    number: int
    title: str
    state: str
    url: str
    author: str | None = None
    body: str | None = None
    relation: str = Field(
        "closes", description='"closes" for a real link, "mentions" for a #N reference'
    )


class RelatedDocument(BaseModel):
    """A Google Doc that appears to describe the work in a PR."""
    title: str
    url: str
    modified_at: str | None = None
    excerpt: str = Field("", description="Document text, truncated for the context budget")
    truncated: bool = False


class PRContext(BaseModel):
    """Everything gathered about a pull request."""
    repo: str
    pr_number: int
    title: str
    author: str
    url: str
    branch: str | None = None
    ticket_keys: list[str] = []
    tickets: list[RelatedTicket] = []
    linked_issues: list[LinkedIssue] = []
    slack_threads: list[RelatedSlackThread] = []
    documents: list[RelatedDocument] = []
    files_changed: int = 0
    additions: int = 0
    deletions: int = 0


class ToolInvocation(BaseModel):
    """
    One external call the pipeline made.

    Recorded so a run's detail view can show exactly which tools ran, what was
    searched for, and what came back -- the difference between "no discussion
    found" and "search never ran".
    """
    service: str
    tool: str
    query: str | None = Field(None, description="Search terms or identifier used")
    result_count: int = 0
    succeeded: bool = True
    detail: str | None = None
    duration_ms: int | None = None
    matches: list[str] = Field(
        default_factory=list,
        description=(
            "What the search actually matched, one short line each. A count "
            "alone cannot be sanity-checked; these let a reader see whether "
            "the query found the right thing."
        ),
    )


class StageState(str, Enum):
    """Lifecycle of one pipeline step."""
    pending = "pending"
    running = "running"
    done = "done"
    skipped = "skipped"
    failed = "failed"


class PipelineStage(BaseModel):
    """
    One step of the PR pipeline, as the dashboard shows it.

    The run detail lists these in order so it is visible what the agent read,
    what it wrote, and what it skipped -- rather than only the end result.
    """
    key: str
    label: str
    kind: str = Field("read", description='"read" or "write"')
    state: StageState = StageState.pending
    detail: str | None = Field(
        None, description="What happened, e.g. '2 tickets' or 'Slack not connected'"
    )


class MergeActionResult(BaseModel):
    """What happened after a pull request merged."""
    jira_transitioned: list[str] = []
    issues_closed: list[str] = []
    qa_notified: bool = False
    qa_brief: str | None = None
    qa_thread_ts: str | None = Field(
        None, description="Slack thread timestamp; ties later replies to this PR"
    )
    qa_slack_text: str | None = Field(
        None, description="Exactly what was posted to Slack, for the timeline"
    )
    qa_email_subject: str | None = None
    qa_email_body: str | None = None
    qa_email_to: list[str] = []
    qa_channel_id: str | None = Field(
        None,
        description=(
            "Channel id Slack resolved the post to. Inbound events identify "
            "channels by id, never by the '#name' typed at registration."
        ),
    )
    qa_email_message_id: str | None = Field(
        None, description="RFC Message-ID; matched against In-Reply-To on replies"
    )
    board_moves: list[str] = Field(
        default_factory=list,
        description=(
            "Project board cards moved, one line per issue. Empty when the "
            "issue is on no board or the card was already in place."
        ),
    )
    errors: list[str] = []


class IntegrationHealthEntry(BaseModel):
    """
    Whether one integration is working, as far as the loops can tell.

    `healthy` is a streak judgement, not a live probe: one failed poll is
    ordinary (a token refresh races, a request times out), and only a run of
    them is a condition someone has to act on.
    """
    service: str
    healthy: bool
    consecutive_failures: int = 0
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    last_error: str | None = None


class FolderEntry(BaseModel):
    """One folder on the machine running Locus."""
    model_config = ConfigDict(from_attributes=True)

    name: str
    path: str


class FolderListing(BaseModel):
    """What the folder picker draws: one folder and the folders inside it."""
    model_config = ConfigDict(from_attributes=True)

    path: str
    parent: str | None = Field(None, description="Null at the top of a drive")
    folders: list[FolderEntry] = []
    roots: list[FolderEntry] = Field(
        default_factory=list, description="Home, and each drive on Windows"
    )
    truncated: bool = Field(
        False, description="True when there were too many folders to list them all"
    )


class FindingDeltaSummary(BaseModel):
    """
    What moved between the previous analysis of a pull request and this one.

    Findings are identified by file and title rather than line number: an edit
    above a finding shifts it, and a shifted finding is the same finding.

    "Resolved" means the finding is no longer reported, which is not the same
    as fixed -- deleting the file resolves one too. The rendering says so.
    """
    resolved: list[str] = []
    persisting: list[str] = []
    introduced: list[str] = []


class PRAnalysisResult(BaseModel):
    """Result of the full PR analysis pipeline."""
    context: PRContext
    confirmed_findings: list[SecurityFinding] = []
    unverified_findings: list[SecurityFinding] = []
    review_findings: list[ReviewFinding] = Field(
        default_factory=list,
        description="Non-security review findings, ordered P1 first",
    )
    summary: str = ""
    pr_comment_posted: bool = False
    slack_posted: bool = False
    doc_url: str | None = Field(
        None, description="Google Doc holding the full report, when exported"
    )
    tool_calls: list[ToolInvocation] = Field(
        default_factory=list,
        description="Every external lookup the pipeline made, in order",
    )
    stages: list[PipelineStage] = Field(
        default_factory=list,
        description="Each pipeline step and whether it ran, was skipped, or failed",
    )
    merge_actions: MergeActionResult | None = None
    # How this run's findings compare with the previous run's on the same pull
    # request. Rendered into the comment so a re-review can start from what
    # moved. Empty on a first analysis, which has nothing to compare against.
    delta: FindingDeltaSummary | None = None
    # How many findings were withheld because someone dismissed them. Reported
    # in the comment rather than silently applied: a scanner that quietly stops
    # mentioning things is worse than one that never mentioned them.
    suppressed_count: int = 0
    errors: list[str] = []


class PRJobStatus(str, Enum):
    """Lifecycle of a queued PR analysis job."""
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"


class ReviewState(str, Enum):
    """
    Where a pull request sits in the senior-dev loop.

    Only `approved` clears the merge gate. `changes_requested` is not terminal
    -- it is the state the loop spends most of its time in, and the one a push
    from the author moves back out of.
    """
    awaiting_review = "awaiting_review"
    changes_requested = "changes_requested"
    approved = "approved"
    merged = "merged"
    # Closed without merging: superseded, abandoned, or opened by mistake.
    # Distinct from `merged` because the change did not land, and distinct
    # from the live states because nobody is waiting on it. Without this the
    # only way to leave the loop was to merge, so an abandoned pull request
    # stayed "in flight" forever and pinned its task's stage on the board.
    closed = "closed"


class ReviewOutcome(str, Enum):
    """What happened in one leg of the loop."""
    review_requested = "review_requested"
    approved = "approved"
    changes_requested = "changes_requested"
    commented = "commented"
    # The author pushed after changes were requested: a new round begins.
    resubmitted = "resubmitted"


class ReviewRound(BaseModel):
    """One completed leg, as stored."""
    model_config = ConfigDict(from_attributes=True)

    round_number: int
    outcome: ReviewOutcome
    reviewer: str | None = None
    body: str | None = None
    head_sha: str | None = None
    created_at: datetime | None = None


class PRReviewSummary(BaseModel):
    """A pull request's current position in the review loop."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    repo: str
    pr_number: int
    pr_url: str | None = None
    pr_title: str | None = None
    author: str | None = None
    state: ReviewState
    round_number: int
    last_reviewer: str | None = None
    updated_at: datetime | None = None


class PRReviewDetail(PRReviewSummary):
    """The same, plus the full round history and the outstanding asks."""
    pending_asks: list[str] = Field(
        default_factory=list,
        description="Model-written checklist from the last changes-requested review",
    )
    rounds: list[ReviewRound] = Field(default_factory=list)


class PRReviewList(BaseModel):
    """The review queue, with a count per state for the dashboard header."""
    reviews: list[PRReviewSummary] = []
    total: int = 0
    awaiting_review: int = 0
    changes_requested: int = 0
    approved: int = 0


class ReviewerContact(BaseModel):
    """Where one reviewer is reachable, beyond their GitHub login."""
    login: str
    slack: str | None = None
    email: str | None = None


class CommunicationEvent(BaseModel):
    """One message searched, sent, or received about a pull request."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    loop: str = Field(..., description='"review", "qa", "context", "deploy" or "asked"')
    direction: str = Field(..., description='"searched", "sent", or "received"')
    channel: str = Field(..., description='"slack", "email", or "github"')
    participant: str | None = None
    target: str | None = None
    subject: str | None = None
    body: str | None = None
    query: str | None = None
    permalink: str | None = None
    outcome: str | None = None
    succeeded: bool = True
    created_at: datetime | None = None

    # True when this message was found on a sibling pull request for the same
    # work item and reused as context, rather than found on this one. The
    # reviewer was given it either way, so it belongs on the timeline -- but
    # labelled, so it does not read as discussion about this pull request.
    inherited: bool = False


class PRActivity(BaseModel):
    """
    Everything that happened on one pull request, both loops together.

    The review state and QA state are included alongside the message log so
    the UI can render "what is happening now" and "what happened" from one
    request rather than stitching three.
    """
    repo: str
    pr_number: int
    pr_url: str | None = None
    pr_title: str | None = None

    review: PRReviewDetail | None = None
    reviewer_contacts: list[ReviewerContact] = []

    # QA side. Absent until the PR merges and the test team is notified.
    qa_notified: bool = False
    qa_resolved: bool | None = None
    qa_channel: str | None = None
    qa_recipients: list[str] = []

    events: list[CommunicationEvent] = []


class WorklistKind(str, Enum):
    """What kind of attention an item needs."""
    changes_requested = "changes_requested"
    qa_rejected = "qa_rejected"
    qa_unanswered = "qa_unanswered"
    approved_not_merged = "approved_not_merged"
    delivery_failed = "delivery_failed"
    # Tested, and production does not have it.
    deploy_stopped = "deploy_stopped"
    # The agent asked something, or proposes to split the work.
    asked = "asked"
    # Its pull request cannot be merged, and it did not get that fixed.
    stuck = "stuck"
    awaiting_review = "awaiting_review"


class WorklistItem(BaseModel):
    """One thing a person can act on, with the words that prompted it."""
    kind: WorklistKind
    blocked_on_you: bool
    repo: str
    pr_number: int
    pr_url: str | None = None
    headline: str
    detail: list[str] = Field(
        default_factory=list,
        description="Model-written checklist; for scanning, not for acting",
    )
    quotes: list[str] = Field(
        default_factory=list,
        description="The asker's own words, which is what someone acts on",
    )
    actor: str | None = None
    age_hours: float = 0.0
    round_number: int = 1
    from_human: bool = Field(
        True,
        description="A person asked, rather than a model producing a finding",
    )


class WorklistTask(BaseModel):
    """
    One work item, and everything outstanding across the PRs that touch it.

    Grouped by task rather than pull request: a ticket spanning three PRs is
    one thing that has been running for two weeks, not three young items.
    """
    key: str
    repo: str
    title: str | None = None
    pull_requests: list[int] = Field(default_factory=list)
    items: list[WorklistItem] = Field(default_factory=list)
    needs_you: bool = False
    age_hours: float = 0.0
    round_number: int = 1


class Worklist(BaseModel):
    """The two sections the dashboard renders."""
    needs_you: list[WorklistTask] = []
    waiting_on_others: list[WorklistTask] = []
    total_needs_you: int = 0


class TaskSource(str, Enum):
    """Where an assigned work item came from."""
    github = "github"
    jira = "jira"


class AssignedItem(BaseModel):
    """
    One issue or ticket assigned to the user, as the source reported it.

    Deliberately source-shaped rather than normalized into `RelatedTicket`:
    that type describes a ticket found *from* a pull request, where this
    describes work that may have no pull request at all yet.
    """
    source: TaskSource
    key: str = Field(..., description='Jira key, or "owner/repo#N" for a GitHub issue')
    title: str
    url: str
    state: str | None = None
    status: str | None = Field(None, description="Jira status name, or GitHub state")
    assignee: str | None = None
    repo: str | None = Field(None, description="Only set for GitHub issues")
    number: int | None = Field(None, description="Only set for GitHub issues")
    issue_type: str | None = None
    priority: str | None = None
    body: str | None = None
    updated_at: datetime | None = None


class LinkedBranch(BaseModel):
    """
    A branch linked to an issue through GitHub's Development panel.

    Only branches linked affirmatively -- via the "create a branch" button or
    the `createLinkedBranch` mutation -- appear here. A branch that merely
    happens to name the issue is not one of these, and is not treated as one.
    """
    name: str
    repo: str | None = None


class LinkedPullRequest(BaseModel):
    """
    A pull request GitHub reports as closing an issue.

    Distinct from `TaskPullRequest`, which describes a PR Locus has analyzed
    and holds review state for. This is the raw edge as GitHub reports it, and
    may name a pull request Locus has never seen.
    """
    repo: str
    pr_number: int
    title: str | None = None
    url: str | None = None
    state: str | None = None
    is_draft: bool = False
    merged: bool = False


class IssueLinks(BaseModel):
    """What GitHub's link graph says is being done about one issue."""
    branches: list[LinkedBranch] = Field(default_factory=list)
    pull_requests: list[LinkedPullRequest] = Field(default_factory=list)


class AuthoringMode(str, Enum):
    """
    Who writes the code for a work item.

    `assisted` is a person; `autonomous` hands the ticket to the authoring
    driver, which opens a pull request that flows through the same analysis,
    review and QA pipeline. Assisted is the fallback everywhere -- a mode that
    writes code on its own is never inherited by accident.
    """
    assisted = "assisted"
    autonomous = "autonomous"


class TaskStage(str, Enum):
    """
    How far along the automated pipeline one task has travelled.

    This is the spine of the task card: everything between `assigned` and
    `done` is automated, so a stage that has not been reached is a statement
    about where the work actually is, not about what Locus failed to do.

    `blocked` is deliberately not a stage -- a task is blocked *at* a stage,
    and collapsing the two would lose where it stalled.
    """
    assigned = "assigned"
    # The authoring agent is writing, or has written, the first draft.
    #
    # Rendered only when the resolved mode is autonomous -- the same rule
    # `changes_requested` follows, because a greyed-out step implies work that
    # was skipped rather than a step that was never available.
    authoring = "authoring"
    branch_created = "branch_created"
    in_progress = "in_progress"
    analyzed = "analyzed"
    in_review = "in_review"
    changes_requested = "changes_requested"
    approved = "approved"
    merged = "merged"
    # On its way to where the testers try it. Shown only with staging set.
    staging = "staging"
    testing = "testing"
    # Signed off. The last stage for work that is not deployed.
    done = "done"
    deploying = "deploying"
    live = "live"


# Display order. The card renders every stage, so one not yet reached reads as
# "not there yet" rather than being absent from the picture entirely.
TASK_STAGE_ORDER: list[TaskStage] = [
    TaskStage.assigned,
    TaskStage.authoring,
    TaskStage.branch_created,
    TaskStage.in_progress,
    TaskStage.analyzed,
    TaskStage.in_review,
    TaskStage.changes_requested,
    TaskStage.approved,
    TaskStage.merged,
    TaskStage.staging,
    TaskStage.testing,
    TaskStage.done,
    TaskStage.deploying,
    TaskStage.live,
]


class TaskStageStatus(BaseModel):
    """One step of the task pipeline, as the card's stepper renders it."""
    stage: TaskStage
    label: str
    state: StageState = StageState.pending
    detail: str | None = None


class TaskPullRequest(BaseModel):
    """A pull request opened against a task, with its review position."""
    repo: str
    pr_number: int
    url: str | None = None
    title: str | None = None
    author: str | None = None
    review_state: ReviewState | None = None
    round_number: int = 1
    last_reviewer: str | None = None


class TaskSummary(BaseModel):
    """
    Where a work item stands, in three short sentences.

    Worked out from what is known and never written by a model, so it cannot be
    wrong in the way a model is.
    """
    now: str
    # "You", "The coding agent", "@lead", "The testers", "The DevOps team"...
    waiting_for: str
    needs_you: bool = False
    next: str


class AgentPart(BaseModel):
    """One piece of a split the agent proposes."""
    repo: str
    title: str
    body: str = ""
    # Positions of the earlier parts that have to be merged first.
    after: list[int] = Field(default_factory=list)


class AgentInquiry(BaseModel):
    """What the agent wants to know, or how it wants to split the work."""
    id: int
    body: str = ""
    parts: list[AgentPart] = Field(default_factory=list)
    at: datetime


class TaskPartLine(BaseModel):
    """One of the work items a larger one was split into."""
    task_key: str | None = None
    repo: str
    title: str
    finished: bool = False


class TaskRelease(BaseModel):
    """A merged change on its way to staging or production."""
    step: str  # staging | production
    environment: str
    state: str  # waiting | blocked | failed | live | rolled_back
    verified: bool = False
    asked: bool = False
    who: str | None = None
    detail: str | None = None
    link: str | None = None
    changed_at: datetime | None = None


class TaskMoment(BaseModel):
    """One line of a work item's history."""
    at: datetime
    title: str
    query: str | None = None
    body: str | None = None
    link: str | None = None
    failed: bool = False
    # Set on the person's own notes, which can be removed.
    note_id: int | None = None


class PastTask(BaseModel):
    """A work item Locus has seen, whether or not it is still on the board."""
    key: str
    title: str
    url: str = ""
    status: str | None = None
    finished: bool = False
    seen_at: datetime


class TaskNoteCreate(BaseModel):
    task_key: str
    text: str = Field(..., min_length=1, max_length=4000)


class TaskKeyRequest(BaseModel):
    task_key: str


class TaskChatResponse(BaseModel):
    conversation_id: int


class AgentAnswer(BaseModel):
    task_key: str
    answer: str = Field(..., min_length=1, max_length=4000)


class SplitDecision(BaseModel):
    task_key: str
    # False has the work written as one.
    agree: bool


class InboxEntry(BaseModel):
    """A Slack message to the person, and what became of it."""
    id: int
    who: str
    place: str | None = None
    private: bool = False
    text: str
    link: str | None = None
    state: str  # waiting | answered | done
    task_keys: list[str] = Field(default_factory=list)
    told: str | None = None
    at: datetime


class Inbox(BaseModel):
    entries: list[InboxEntry] = Field(default_factory=list)
    # False without the person's own Slack token. Not read is not the same as
    # nothing there, and the page has to say which.
    readable: bool = False
    slack_connected: bool = False


class InboxUpdate(BaseModel):
    done: bool


class TaskCard(BaseModel):
    """
    One assigned work item and everything Locus knows about its progress.

    The card is keyed by work item rather than pull request for the same
    reason `WorklistTask` is: one ticket routinely spans several pull
    requests, and a per-PR card shows a two-week round trip as three young
    items.
    """
    key: str
    source: TaskSource
    title: str
    url: str
    status: str | None = None
    assignee: str | None = None
    issue_type: str | None = None
    priority: str | None = None
    updated_at: datetime | None = None

    # The requirement in the words of whoever filed it. Carried on the card
    # because it is what the report document is written from, and because a
    # task with no pull request yet has nothing else describing what it is.
    description: str | None = None

    stage: TaskStage = TaskStage.assigned
    stages: list[TaskStageStatus] = Field(default_factory=list)
    pull_requests: list[TaskPullRequest] = Field(default_factory=list)

    # Branches linked through GitHub's Development panel. Carried on the card
    # because a linked branch with no pull request yet is the only evidence
    # that work has started, and without it the card reads as untouched.
    linked_branches: list[LinkedBranch] = Field(default_factory=list)

    # The work item's written record, when one exists.
    #
    # Carried on the card rather than only on the detail response because this
    # is the link handed to the senior dev and the testing team -- the thing
    # someone opens the board to fetch and paste. Requiring them to expand a
    # task first to find it made the one artefact the pipeline produces for
    # other people the hardest thing on the page to reach.
    #
    # Null until a document exists. The board never creates one: that is
    # `report_sync.ensure_for_ticket`, called from the detail view, because
    # creating from a listing would open a document for every assigned item
    # the first time anybody loaded the page.
    doc_url: str | None = None

    # Reused verbatim from `worklist.build` so the board and the worklist
    # cannot disagree about what needs attention.
    items: list[WorklistItem] = Field(default_factory=list)
    needs_you: bool = False
    blocked_reason: str | None = None
    age_hours: float = 0.0
    round_number: int = 1

    # Who writes the code for this work item, resolved through the same
    # `agent_settings` chain a run would use -- so the chip and the run cannot
    # disagree. `handed_back` reads as attention rather than error in the UI:
    # it is the mode working, not the mode failing.
    authoring_mode: AuthoringMode = AuthoringMode.assisted
    authoring_source: str = "unset"
    handed_back: bool = False
    handed_back_reason: str | None = None
    authoring_attempts: int = 0
    # Whether the authoring driver is running against this work item right
    # now. Derived from an `AuthoringAttempt` row in the `running` state, not
    # stored on the card: the run takes minutes and the board is polled, so
    # the card has to be able to say "the agent is writing this" rather than
    # showing `assigned` throughout.
    authoring_active: bool = False
    # When that run started, so the UI can show how long it has been going.
    authoring_started_at: datetime | None = None

    summary: TaskSummary | None = None
    inquiry: AgentInquiry | None = None
    parts: list[TaskPartLine] = Field(default_factory=list)
    part_of: str | None = None
    release: TaskRelease | None = None


class TaskBoard(BaseModel):
    """Every assigned task, ordered by whether it is waiting on you."""
    needs_you: list[TaskCard] = []
    in_flight: list[TaskCard] = []

    # Work that finished in the last week. Separate from the two queues above
    # rather than a stage within them: it is a record, not something to act on.
    recently_done: list[TaskCard] = []

    # Open work only -- the badge answers "how much is on my plate", so it must
    # not grow every time something ships.
    total: int = 0

    # Which sources actually answered. A source that failed is reported rather
    # than rendered as "nothing assigned", which would read as an empty queue.
    github_available: bool = True
    jira_available: bool = True
    unavailable: list[str] = []


class TaskDetail(BaseModel):
    """
    One task's full pipeline: every stage, every message, every round.

    Returned as a single payload rather than stitched client-side for the same
    reason `PRActivity` is -- the UI shows these interleaved on one timeline,
    and separate requests would let the halves disagree about ordering.
    """
    card: TaskCard

    # The analysis of the most recent pull request on this task. Findings are
    # never carried across rounds; this is whatever the latest run produced.
    analysis: PRAnalysisResult | None = None
    job_status: str | None = None
    job_error: str | None = None

    reviews: list[PRReviewDetail] = []
    reviewer_contacts: list[ReviewerContact] = []

    qa_notified: bool = False
    qa_resolved: bool | None = None
    qa_channel: str | None = None
    qa_recipients: list[str] = []

    # Every message searched, sent and received for this work item, across
    # every pull request that touched it.
    events: list[CommunicationEvent] = []

    # Everything that happened, oldest first: what `events` holds and the rest.
    history: list[TaskMoment] = []
    # What could not be read about it, the last time.
    problem: str | None = None
    # The whole record, ready to be copied.
    markdown: str = ""

    # The task's report document. Null when Docs is not connected -- the task
    # renders without a link rather than the view failing.
    doc_url: str | None = None


class MergeMethod(str, Enum):
    """How an auto-merge lands the branch. Mirrors GitHub's own options."""
    squash = "squash"
    merge = "merge"
    rebase = "rebase"


class MergeGateResult(BaseModel):
    """
    Why an approved PR was or was not merged automatically.

    Blockers are surfaced rather than swallowed: a PR that stays open after an
    approval, with no explanation, reads as the feature being broken.
    """
    attempted: bool = False
    merged: bool = False
    blockers: list[str] = []
    detail: str | None = None


class RepoRegister(BaseModel):
    """Register a repository for PR analysis."""
    repo: str = Field(..., description='Repository as "owner/name"', pattern=r"^[\w.-]+/[\w.-]+$")
    slack_channel: str | None = Field(
        None, description="Channel for PR summaries, e.g. #dev-updates"
    )
    export_to_docs: bool = Field(
        False, description="Also write each analysis to a Google Doc"
    )
    context_docs: list[str] = Field(
        default_factory=list,
        description="Google Doc URLs or ids to always feed the reviewer as context",
    )
    qa_emails: list[str] = Field(
        default_factory=list,
        description="Test team addresses notified when a PR merges",
    )
    jira_done_status: str = Field(
        "Done", description="Jira status to move tickets to on merge"
    )
    close_issues_on_merge: bool = Field(
        True, description="Close linked GitHub issues when the PR merges"
    )
    devops_slack_channel: str | None = Field(
        None,
        description=(
            "Where the DevOps team is asked to deploy what the testers passed. "
            "Blank means the work is done once it is tested."
        ),
    )
    devops_contacts: list[str] = Field(
        default_factory=list, description="Names of the DevOps team, as Slack shows them"
    )
    staging_environment: str | None = Field(
        None,
        description=(
            "What GitHub calls staging under Deployments. With it set, the "
            "testers are asked once staging has the change."
        ),
    )
    production_environment: str | None = Field(
        None, description='What GitHub calls production. Blank is "production"'
    )
    close_on_qa_signoff: bool = Field(
        False,
        description=(
            "Hold the ticket and linked issues open until the testing team "
            "signs off, instead of closing them at merge"
        ),
    )
    reviewers: list[str] = Field(
        default_factory=list,
        description="GitHub logins of the senior devs who review this repo",
    )
    reviewer_contacts: str | None = Field(
        None,
        description=(
            "Where each reviewer is reachable, one per line: "
            "github-login, @slack-handle, email@company.com"
        ),
    )
    review_slack_channel: str | None = Field(
        None,
        description=(
            "Channel for review requests and changes-requested pings. "
            "Falls back to slack_channel when unset."
        ),
    )
    auto_merge_on_approval: bool = Field(
        False,
        description=(
            "Merge automatically once approved and the merge gate passes. "
            "Off unless turned on deliberately."
        ),
    )
    merge_method: MergeMethod = Field(
        MergeMethod.squash, description="How an auto-merge lands the commits"
    )
    project_board_sync: bool = Field(
        True,
        description=(
            "Move each linked issue's GitHub Projects card as the pipeline "
            "advances. Needs the 'project' OAuth scope, which 'repo' does not "
            "imply."
        ),
    )
    project_column_map: str | None = Field(
        None,
        description=(
            "Stage to column, one 'stage: column' per line. Blank uses the "
            "default map; a stage left out of a non-empty map moves no card."
        ),
    )
    authoring_mode: AuthoringMode = Field(
        AuthoringMode.assisted,
        description=(
            "Who writes the code for this repo's tickets. Autonomous sends "
            "the brief to the configured authoring model, which is remote."
        ),
    )
    autonomous_max_rounds: int = Field(
        2,
        ge=0,
        le=10,
        description="The first attempt plus this many reworks before handing back",
    )
    preset_label: str | None = Field(
        None, description="Display only; the resolver decides what a run does"
    )
    source_path: str | None = Field(
        None,
        description=(
            "Where this repo is checked out locally. Blank falls back to "
            "LOCUS_CODE_ROOT, and failing that to a managed clone."
        ),
    )
    prepare_command: str | None = Field(
        None,
        description="Run once in the fresh worktree before the agent (uv sync, npm ci)",
    )
    test_command: str | None = Field(
        None, description="The authoring test gate. Blank means no gate."
    )


class DriverOptions(BaseModel):
    """
    One authoring driver's model and reasoning level.

    Both optional and both meaning "let the CLI choose" when blank. The
    reasoning level is stored as the plain level ("high") rather than as the
    flag, because the three CLIs spell it three different ways and a stored
    spelling stops being usable the moment the driver changes.
    """
    model: str | None = None
    effort: str | None = None


class DriverCapability(BaseModel):
    """
    What one installed driver accepts, for the form to render.

    Returned by the backend rather than hard-coded in the client so there is
    one list: the form offers exactly the levels the driver validates against,
    and a level the CLI would reject cannot be chosen.
    """
    name: str
    label: str
    effort_levels: list[str] = []
    # Discovered from the CLI where it can answer, and otherwise the values its
    # own documentation names. Never a hand-written catalogue: a model id that
    # does not exist is a failed attempt that spends the bound. The form pairs
    # this with a custom entry, because any such list goes stale.
    model_choices: list[str] = []


class PRAgentDefaultsUpdate(BaseModel):
    """
    Account-wide fallbacks applied to every repo that does not override them.

    These exist so a repo nobody registered still exports its report and
    emails the test team, instead of quietly doing neither.
    """
    slack_channel: str | None = Field(
        None, description="Default channel for PR summaries, e.g. #dev-updates"
    )
    export_to_docs: bool = Field(
        False, description="Write every analysis to a Google Doc by default"
    )
    qa_emails: list[str] = Field(
        default_factory=list,
        description="Test team addresses notified on merge, for every repo",
    )
    jira_done_status: str = Field(
        "Done", description="Jira status to move tickets to on merge"
    )
    close_issues_on_merge: bool = Field(
        True, description="Close linked GitHub issues when a PR merges"
    )
    devops_slack_channel: str | None = Field(
        None,
        description=(
            "Where the DevOps team is asked to deploy what the testers passed. "
            "Blank means the work is done once it is tested."
        ),
    )
    devops_contacts: list[str] = Field(
        default_factory=list, description="Names of the DevOps team, as Slack shows them"
    )
    staging_environment: str | None = Field(
        None,
        description=(
            "What GitHub calls staging under Deployments. With it set, the "
            "testers are asked once staging has the change."
        ),
    )
    production_environment: str | None = Field(
        None, description='What GitHub calls production. Blank is "production"'
    )
    close_on_qa_signoff: bool = Field(
        False,
        description=(
            "Hold work items open until the testing team signs off, for every "
            "repo"
        ),
    )
    reviewers: list[str] = Field(
        default_factory=list,
        description="Default senior-dev GitHub logins, for every repo",
    )
    reviewer_contacts: str | None = Field(
        None, description="Default reviewer contact lines"
    )
    review_slack_channel: str | None = Field(
        None, description="Default channel for review-loop notifications"
    )
    auto_merge_on_approval: bool = Field(
        False, description="Auto-merge approved PRs by default"
    )
    merge_method: MergeMethod = Field(
        MergeMethod.squash, description="Default auto-merge method"
    )
    project_board_sync: bool = Field(
        True, description="Keep GitHub Projects cards in step, for every repo"
    )
    project_column_map: str | None = Field(
        None, description="Default stage-to-column map, one entry per line"
    )
    authoring_mode: AuthoringMode = Field(
        AuthoringMode.assisted,
        description=(
            "Who writes the code for this repo's tickets. Autonomous sends "
            "the brief to the configured authoring model, which is remote."
        ),
    )
    autonomous_max_rounds: int = Field(
        2,
        ge=0,
        le=10,
        description="The first attempt plus this many reworks before handing back",
    )
    preset_label: str | None = Field(
        None, description="Display only; the resolver decides what a run does"
    )
    source_path: str | None = Field(
        None,
        description=(
            "Where this repo is checked out locally. Blank falls back to "
            "LOCUS_CODE_ROOT, and failing that to a managed clone."
        ),
    )
    prepare_command: str | None = Field(
        None,
        description="Run once in the fresh worktree before the agent (uv sync, npm ci)",
    )
    test_command: str | None = Field(
        None, description="The authoring test gate. Blank means no gate."
    )
    context_docs: list[str] = Field(
        default_factory=list,
        description=(
            "Google Docs read as context on every run, for every repo. These "
            "accumulate with a repo's own rather than being overridden by them"
        ),
    )

    # ---- the agent runtime -------------------------------------------------
    #
    # How this account's agent runs, as opposed to which tickets it may write.
    # Every field is optional and None means inherit: the environment variable
    # first, then the code's constant. That is what lets an account set only
    # the model and keep the deployment's command template, and it is why the
    # UI sends null for a blank field rather than an empty string.
    authoring_driver: str | None = Field(
        None, description="opencode | none. Blank inherits LOCUS_AUTHORING_DRIVER."
    )
    authoring_model: str | None = Field(
        None,
        description=(
            "Pins the authoring model for reproducibility across attempts. "
            "Blank lets the driver use its own."
        ),
    )
    authoring_command: str | None = Field(
        None,
        description=(
            "The invocation template, e.g. 'opencode run --prompt-file "
            "{prompt} --cwd {workspace}'. A template, because the CLI moves."
        ),
    )
    authoring_context: str | None = Field(
        None,
        description=(
            "full | ticket_only -- how much of the brief leaves the machine. "
            "ticket_only drops the Slack transcript and issue bodies."
        ),
    )
    authoring_timeout_seconds: int | None = Field(
        None, ge=60, le=7200, description="Wall clock for one attempt"
    )
    max_changed_files: int | None = Field(
        None, ge=1, le=500, description="Diff size cap, in files"
    )
    max_changed_lines: int | None = Field(
        None, ge=1, le=100000, description="Diff size cap, in lines"
    )
    max_open_autonomous_prs: int | None = Field(
        None,
        ge=0,
        le=50,
        description=(
            "Agent-authored pull requests that may be open at once per repo. "
            "Reviewer attention is the scarce resource this mode spends."
        ),
    )
    agent_commit_name: str | None = Field(
        None, max_length=120, description="Name on the agent's own commits"
    )
    agent_commit_email: str | None = Field(
        None,
        max_length=255,
        description=(
            "Address on the agent's own commits. Also how a human's commits "
            "on a branch are told apart from a previous attempt's."
        ),
    )
    code_root: str | None = Field(
        None,
        description=(
            "A folder holding many repos, e.g. E:/Github. Used when a repo "
            "sets no source_path of its own."
        ),
    )
    workspace_root: str | None = Field(
        None, description="Where the agent's throwaway worktrees are cut. Blank uses temp."
    )
    allow_in_place: bool | None = Field(
        None,
        description=(
            "Let the agent work directly in the source checkout. Off unless a "
            "tree genuinely cannot be worktree'd -- it shares a working tree "
            "with a human, and git checkout becomes destructive."
        ),
    )
    workspace_ttl_days: int | None = Field(
        None, ge=0, le=90, description="How long kept-on-failure worktrees survive"
    )
    autonomous_pr_reviewers: str | None = Field(
        None,
        description=(
            "GitHub logins asked to review the pull requests the agent opens, "
            "one per line. Separate from `reviewers`, which only addresses the "
            "review loop's Slack pings. Blank requests nobody."
        ),
    )

    # What starts the agent. `authoring_mode` decides whether it may write at
    # all; these decide whether a person has to press the button. Account-level
    # only -- the per-repo and per-item axis is `authoring_mode`.
    auto_start_on_assignment: bool = Field(
        False,
        description=(
            "Start writing as soon as a work item is assigned to you, with no "
            "click. Off by default: a morning's assigned tickets can open a "
            "pull request each, and the open-PR cap is what bounds it."
        ),
    )
    auto_start_on_review: bool = Field(
        True,
        description=(
            "Start a rework as soon as a reviewer requests changes. On by "
            "default, because this already happened before it was a setting."
        ),
    )
    auto_start_on_qa: bool = Field(
        True,
        description=(
            "Start a fix as soon as the testing team reports the change is "
            "broken. On by default, for the same reason."
        ),
    )

    auto_start_on_checks: bool = Field(
        True,
        description=(
            "Repair the agent's own pull requests when their checks fail or "
            "they conflict, up to three times each"
        ),
    )
    auto_start_on_deploy: bool = Field(
        True, description="Look for the cause when a deployment of its work fails"
    )
    split_without_asking: bool = Field(
        False, description="Split a large work item into issues without asking first"
    )
    authoring_at_once: int | None = Field(
        None, ge=1, le=8, description="How many work items the agent writes at a time"
    )
    answer_questions: bool = Field(
        False,
        description=(
            "Answer colleagues who ask in Slack about a work item. Off by "
            "default, because it speaks in your name."
        ),
    )

    authoring_driver_options: dict[str, DriverOptions] = Field(
        default_factory=dict,
        description=(
            "Model and reasoning level per driver, keyed by driver name. Kept "
            "per driver because neither value is portable: a model name is one "
            "provider's catalogue entry, and the three CLIs spell reasoning "
            "three different ways."
        ),
    )

    calendar_sweep_minutes: int | None = Field(
        None, ge=5, le=1440, description="How often your calendars are swept"
    )
    calendar_lookahead_days: int | None = Field(
        None, ge=1, le=90, description="How far ahead the sweep looks"
    )


class PRAgentDefaults(PRAgentDefaultsUpdate):
    """Stored account-wide fallbacks."""
    model_config = ConfigDict(from_attributes=True)


class AgentRuntimeResolved(BaseModel):
    """
    What the agent will actually use, after account, environment and constant.

    Rendered as the placeholder under each blank field, which is what makes
    "blank inherits" legible rather than mysterious -- an empty box with no
    hint is where someone types a guess. Nothing here is a secret: these are
    paths, bounds and a model id, so unlike the model backend's key the values
    themselves are returned.
    """
    driver: str
    model: str
    command: str
    context_mode: str
    timeout_seconds: int
    max_changed_files: int
    max_changed_lines: int
    max_open_prs: int
    agent_name: str
    agent_email: str
    code_root: str
    workspace_root: str
    allow_in_place: bool
    workspace_ttl_days: int
    pr_reviewers: list[str] = []
    calendar_sweep_minutes: int
    calendar_lookahead_days: int
    # The drivers this deployment can actually run, and what each accepts.
    drivers: list[DriverCapability] = []
    # True when this account has saved any runtime setting of its own. The UI
    # says "your settings" or "this deployment's default" from it.
    configured: bool = False


class EffectiveSetting(BaseModel):
    """One resolved setting and which layer supplied it."""
    value: object = None
    source: str = Field(
        "unset", description='"repo", "defaults", or "unset"'
    )


class RepoRegistration(BaseModel):
    """A registered repository."""
    id: int
    repo: str
    slack_channel: str | None = None
    export_to_docs: bool = False
    context_docs: list[str] = []
    qa_emails: list[str] = []
    jira_done_status: str = "Done"
    close_issues_on_merge: bool = True
    close_on_qa_signoff: bool = False
    devops_slack_channel: str | None = None
    devops_contacts: list[str] = []
    staging_environment: str | None = None
    production_environment: str | None = None
    reviewers: list[str] = []
    reviewer_contacts: str | None = None
    review_slack_channel: str | None = None
    auto_merge_on_approval: bool = False
    merge_method: MergeMethod = MergeMethod.squash
    project_board_sync: bool = True
    project_column_map: str | None = None
    authoring_mode: AuthoringMode = AuthoringMode.assisted
    autonomous_max_rounds: int = 2
    preset_label: str | None = None
    source_path: str | None = None
    prepare_command: str | None = None
    test_command: str | None = None
    enabled: bool = True
    webhook_url: str | None = Field(
        None, description="Payload URL to paste into GitHub"
    )
    webhook_secret: str | None = Field(
        None, description="Shown once at creation; not retrievable afterwards"
    )

    model_config = ConfigDict(from_attributes=True)


class AuthoringAttemptEntry(BaseModel):
    """One recorded run of the authoring driver, opened or not."""
    id: int
    ticket_key: str
    repo: str | None = None
    pr_number: int | None = None
    attempt: int
    # initial | changes_requested | qa_rejected
    trigger: str
    driver: str
    model: str | None = None
    context_mode: str | None = None
    opened: bool = False
    # It asked or proposed something instead of writing.
    noted: bool = False
    error: str | None = None
    files_changed: int = 0
    lines_changed: int = 0
    duration_seconds: float = 0.0
    created_at: datetime | None = None


class AuthoringRunResponse(BaseModel):
    """What one click of "write this" produced."""
    ticket_key: str
    opened: bool
    pr_number: int | None = None
    pr_url: str | None = None
    branch: str | None = None
    attempt: int
    attempts_remaining: int
    driver: str
    model: str | None = None
    files_changed: int = 0
    lines_changed: int = 0
    error: str | None = None
    # Set when this outcome ended autonomous mode for the work item.
    handed_back_reason: str | None = None


class AuthoringPreset(BaseModel):
    """
    A named starting point for the authoring dials.

    Applied at write time only. The values here are copied into form state and
    the resolver never reads this -- a preset expanded at read time would be a
    second resolution layer above `resolve_settings`.
    """
    name: str
    label: str
    description: str
    values: dict[str, object]


class AuthoringPresetList(BaseModel):
    presets: list[AuthoringPreset]


class WorkItemModeUpdate(BaseModel):
    """
    An authoring override for one work item.

    Every field is optional and `None` means "inherit" rather than "assisted".
    Rows here are sparse by design: an absent row is the ordinary case, and
    clearing every field deletes it rather than storing a row of nulls that
    reads as a deliberate choice.
    """
    authoring_mode: AuthoringMode | None = Field(
        None, description="Null clears the override and inherits from the repo"
    )
    autonomous_max_rounds: int | None = Field(
        None, ge=0, le=10, description="Null inherits the repo or account bound"
    )


class WorkItemMode(BaseModel):
    """
    The authoring mode a run on this work item would actually use.

    `source` is the layer that supplied it -- "work_item", "repo", "defaults",
    "unset", or "handed_back" -- so a mode the user did not expect can be
    traced to the setting responsible rather than guessed at.
    """
    task_key: str
    authoring_mode: AuthoringMode
    autonomous_max_rounds: int
    source: str
    rounds_source: str
    # The stored override, if there is one. Distinct from the resolved value:
    # the UI renders the toggle from this and the caption from `source`.
    override: AuthoringMode | None = None
    handed_back: bool = False
    handed_back_reason: str | None = None
    handed_back_at: datetime | None = None
    preset_label: str | None = None


class RepoRegistrationList(BaseModel):
    """All repositories registered by a user."""
    repos: list[RepoRegistration]
    total: int


class PRJobResponse(BaseModel):
    """Status of a PR analysis job."""
    id: int
    status: PRJobStatus
    repo: str
    pr_number: int
    action: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    error: str | None = None
    # Carried on the list response too, so the run list can show which steps
    # ran without expanding each row.
    stages: list[PipelineStage] = []
    # The searches behind those steps. A count like "2 thread(s)" cannot be
    # sanity-checked without seeing the query and what it matched.
    tool_calls: list[ToolInvocation] = []

    model_config = ConfigDict(from_attributes=True)


class PRJobDetail(PRJobResponse):
    """A job plus its full analysis result, for the dashboard detail view."""
    result: PRAnalysisResult | None = None


class CapabilityStatus(BaseModel):
    """One concrete thing the pipeline can or cannot do."""
    key: str
    label: str
    available: bool
    required: bool = False
    hint: str = ""


class ServiceStatus(BaseModel):
    """A service and its individual capabilities."""
    key: str
    label: str
    connected: bool
    required: bool = False
    capabilities: list[CapabilityStatus] = []


class PRAgentSummary(BaseModel):
    """Headline counts for the PR agent dashboard."""
    total_jobs: int = 0
    completed: int = 0
    failed: int = 0
    running: int = 0
    queued: int = 0
    repos_registered: int = 0
    confirmed_findings: int = 0
    unverified_findings: int = 0
    # Which integrations the pipeline can currently draw on. GitHub is
    # required; the rest degrade to less context rather than failing.
    github_connected: bool = False
    jira_connected: bool = False
    slack_connected: bool = False
    slack_search_enabled: bool = False
    docs_connected: bool = False
    semgrep_available: bool = False
    gitleaks_available: bool = False
    services: list[ServiceStatus] = []
    public_base_url: str | None = None


# ============== Error Schemas ==============

class ErrorResponse(BaseModel):
    """Schema for error responses."""
    detail: str
    error_code: str | None = None


# ============== Adaptive Scheduler ==============

class EventClass(str, Enum):
    """
    How movable a calendar event is.

    Drives the solver: flexible time moves before a team meeting, and a
    hard-fixed event never moves at all.
    """
    HARD_FIXED = "hard_fixed"
    SOFT_FIXED = "soft_fixed"
    FLEXIBLE = "flexible"


class ScheduledEvent(BaseModel):
    """One event on the calendar, as the solver sees it."""
    event_id: str
    title: str
    start: datetime
    end: datetime
    attendee_count: int = 1
    has_external_attendees: bool = False
    event_class: EventClass | None = Field(
        None, description="Explicit classification; inferred when absent"
    )

    @property
    def duration_minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


class ScheduleMove(BaseModel):
    """A proposed change to one event."""
    event_id: str
    title: str
    from_start: datetime | None = Field(
        None, description="Current start; absent for a newly added block"
    )
    to_start: datetime
    duration_minutes: int
    event_class: EventClass
    attendee_count: int = 1
    reason: str = ""


class ScheduleProposal(BaseModel):
    """
    A plan the user must approve before anything changes.

    Never applied automatically for events with other attendees: moving one
    sends invite updates to everyone on it.
    """
    trigger: str = Field(..., description="What prompted the plan")
    timezone: str
    moves: list[ScheduleMove] = []
    additions: list[ScheduleMove] = []
    blocked: list[str] = Field(
        default_factory=list,
        description="Conflicts the solver could not resolve, and why",
    )
    summary: str = ""

    @property
    def requires_approval(self) -> bool:
        """Any move touching another person needs a human decision."""
        return any(m.attendee_count > 1 for m in self.moves)


class Availability(BaseModel):
    """
    Whether the owner can be reached, and until when.

    Carries no event title, attendee, location or description. **The type is
    the enforcement**: a busy reply is posted into a channel other people read,
    and "in a 1:1 with Priya re: restructure" must not be able to reach it.
    There is no field to leak it through.
    """
    state: Literal["free", "busy", "focus", "off_hours"] = "free"
    until: datetime | None = None
    next_free: datetime | None = None


class InterruptionEntry(BaseModel):
    """
    One person who reached you while you were booked, and what Locus said.

    `importance_source` is rendered in plain words on the strip -- "your
    reviewer, mid-round", "names LOC-42, blocked on you", "judged important".
    The third is the only model-made claim there and should read as weaker
    than the other two.
    """
    id: int
    occurred_at: datetime | None = None
    channel: str = "slack"
    participant: str | None = None
    slack_channel: str | None = None
    availability_state: str = "free"
    importance: str = "routine"
    importance_source: str = "classifier"
    replied: bool = False
    reply_body: str | None = None
    excerpt: str | None = None


class TimeAgentSettingsUpdate(BaseModel):
    """
    The calendar agent's dials, one set per user.

    Four default to off, each for its own reason. `enabled`, because a feature
    that starts touching a calendar unasked is the worst first impression
    available. `auto_apply`, because a moved meeting is visible to everyone
    invited. Both auto-replies, because they post to real people -- the same
    category as auto-merge, and they earn the same treatment.
    """
    enabled: bool = False
    auto_apply: bool = Field(
        False,
        description="Act on a plan rather than storing it for you to confirm",
    )
    auto_reply_invites: bool = False
    auto_reply_busy: bool = Field(
        False, description="Answer someone who reaches you while you are booked"
    )
    working_hours_start: str = Field("09:30", pattern=r"^\d{2}:\d{2}$")
    working_hours_end: str = Field("18:30", pattern=r"^\d{2}:\d{2}$")
    protect_focus_blocks: bool = True


class TimeAgentSettingsResponse(TimeAgentSettingsUpdate):
    """Stored settings, plus what could be resolved about the Slack identity."""
    # "U04AB...", not a handle. A Slack mention arrives as `<@U04AB…>` while
    # contacts are stored as handles -- different namespaces that never compare
    # equal, so mention matching silently never fires without this.
    slack_member_id: str | None = None
    timezone: str | None = None

    model_config = ConfigDict(from_attributes=True)


class StoredProposal(BaseModel):
    """A reshuffle the agent proposed, waiting for a human to confirm it."""
    id: int
    trigger: str
    summary: str | None = None
    state: str
    created_at: datetime | None = None
    proposal: "ScheduleProposal"


class SchedulePlanRequest(BaseModel):
    """Ask for a plan without applying it."""
    title: str = Field(..., description="What is being scheduled")
    start: str = Field(..., description="Natural language, e.g. 'tomorrow at 3pm'")
    duration_minutes: int = Field(60, ge=5, le=720)
    attendees: int = Field(1, ge=1, description="How many people are invited")


class ScheduleApplyRequest(BaseModel):
    """Apply a previously reviewed plan."""
    moves: list[ScheduleMove]
    additions: list[ScheduleMove] = []


class DeadlineCreate(BaseModel):
    """Register a due date the scheduler must protect."""
    key: str = Field(..., description="Ticket key or label, e.g. LOC-431")
    title: str
    due_at: datetime
    estimated_minutes: int = Field(60, ge=5, le=2400)
    source: str = Field("manual", description="jira, linear, or manual")
    url: str | None = None


class DeadlineResponse(BaseModel):
    """A tracked deadline."""
    id: int
    key: str
    title: str
    due_at: datetime
    estimated_minutes: int
    source: str
    url: str | None = None
    completed: bool = False

    model_config = ConfigDict(from_attributes=True)


class EventConstraintSet(BaseModel):
    """Override how movable a specific event is."""
    event_id: str
    event_class: EventClass
    note: str | None = None
