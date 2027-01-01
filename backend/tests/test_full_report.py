"""
The written record that goes to the senior dev and the testing team.

The PR comment is a summary read next to the code. This is the opposite
document: the people asked to trust the pipeline's verdict did not watch it
run, and trusting it is only reasonable if they can read what it actually did.

The tests that matter are the ones about what must not be quietly omitted --
a search that matched nothing, a message that failed to send, a step that was
skipped. Each of those is invisible everywhere else in the system, and a report
that drops them reads as a clean run.
"""

from datetime import UTC, datetime, timedelta

from app import models, schemas
from app.services.pipeline import full_report


def _result(**kw):
    ctx = schemas.PRContext(
        repo="acme/widget", pr_number=7, title="Restructure the page",
        author="dev", url="https://github.com/acme/widget/pull/7",
        files_changed=1, additions=7, deletions=8,
        **kw.pop("context", {}),
    )
    return schemas.PRAnalysisResult(context=ctx, **kw)


def _event(**kw):
    defaults = {
        "repo": "acme/widget", "pr_number": 7, "loop": "context",
        "direction": "searched", "channel": "slack", "succeeded": 1,
        "created_at": datetime.now(UTC), "owner_id": 1,
    }
    defaults.update(kw)
    return models.CommunicationEvent(**defaults)


class TestTheRecordIsComplete:
    def test_a_search_that_matched_nothing_still_appears(self):
        """
        The whole reason the query is stored. A search that found nothing and
        a search that never ran produce identical silence everywhere else, and
        only one of them means the requirement context is missing.
        """
        text = full_report.render(
            _result(),
            events=[_event(query="joyyy#7", outcome="no matches")],
        )

        assert "joyyy#7" in text
        assert "no matches" in text

    def test_a_failed_send_is_called_out(self):
        """
        A message nobody received looks exactly like one nobody replied to.
        """
        text = full_report.render(
            _result(),
            events=[_event(
                loop="qa", direction="sent", channel="email",
                target="qa@acme.com", body="Ready to test", succeeded=0,
            )],
        )

        assert "DELIVERY FAILED" in text

    def test_every_review_round_is_recorded_with_its_words(self):
        """
        GitHub reports each review as an isolated event. The round history is
        the thing only Locus has, so the report is where it has to appear.
        """
        review = models.PRReview(
            repo="acme/widget", pr_number=7, state="merged", round_number=2,
            last_reviewer="senior-dev", owner_id=1,
        )
        review.rounds = [
            models.PRReviewRound(
                id=1, round_number=1, outcome="changes_requested",
                reviewer="senior-dev", body='add word "orange" too',
                created_at=datetime.now(UTC),
            ),
            models.PRReviewRound(
                id=2, round_number=2, outcome="approved",
                reviewer="senior-dev", created_at=datetime.now(UTC),
            ),
        ]

        text = full_report.render(_result(), review=review)

        assert 'add word "orange" too' in text
        assert "Round 1" in text and "Round 2" in text

    def test_skipped_and_failed_steps_are_shown(self):
        """
        A step that did not run is the usual reason the report is missing
        something, so listing only the successful ones hides the explanation.
        """
        text = full_report.render(_result(stages=[
            schemas.PipelineStage(
                key="docs", label="Write report", kind="write",
                state=schemas.StageState.failed, detail="401 from Google",
            ),
            schemas.PipelineStage(
                key="fixes", label="Write suggested fixes", kind="write",
                state=schemas.StageState.skipped, detail="no diff lines",
            ),
        ]))

        assert "401 from Google" in text
        assert "skipped" in text

    def test_errors_are_listed(self):
        text = full_report.render(_result(errors=["gitleaks failed"]))

        assert "gitleaks failed" in text


class TestFindingsAreSeparated:
    def test_confirmed_and_unverified_are_not_merged(self):
        """
        The split is the reason the scanner is trusted. Collapsing it in the
        report would hand an unverified finding the authority of a rule match.
        """
        text = full_report.render(_result(
            confirmed_findings=[schemas.SecurityFinding(
                title="Hardcoded secret", severity=schemas.SecuritySeverity.high,
                file_path="a.py", line=3, source=schemas.FindingSource.gitleaks,
                description="an API key is committed",
            )],
            unverified_findings=[schemas.SecurityFinding(
                title="Possible XSS", severity=schemas.SecuritySeverity.medium,
                file_path="b.py", line=9, source=schemas.FindingSource.llm,
                description="unescaped user input",
            )],
        ))

        confirmed_at = text.index("Hardcoded secret")
        unverified_at = text.index("Possible XSS")
        assert text.index("Unverified") > confirmed_at
        assert unverified_at > text.index("Unverified")

    def test_a_review_finding_keeps_its_priority(self):
        text = full_report.render(_result(review_findings=[
            schemas.ReviewFinding(
                title="Malformed HTML", priority=schemas.ReviewPriority.p1,
                category="correctness", file_path="t.html", line=11,
                description="closing tag is broken",
            )
        ]))

        assert "P1" in text
        assert "Malformed HTML" in text


class TestRendering:
    def test_inherited_discussion_is_marked_with_where_it_came_from(self):
        """
        Context the analysis was given by a sibling PR on the same ticket.
        Omitting it understates what the run used; showing it unmarked reads
        as discussion about this PR.

        The earlier pull request is named rather than the row being marked
        generically, because on a retry that is the point of showing it: this
        is what happened last time.
        """
        event = _event(
            pr_number=3, direction="received", body="we agreed on orange"
        )
        event.inherited = True

        text = full_report.render(_result(), events=[event])

        assert "earlier on #3" in text
        assert "we agreed on orange" in text

    def test_a_long_body_is_trimmed_and_says_so(self):
        text = full_report.render(
            _result(), events=[_event(direction="received", body="x" * 5000)]
        )

        assert "trimmed" in text

    def test_timestamps_render_in_the_team_timezone(self):
        """
        These are shared events people discuss with each other, so everyone
        has to read the same wall clock.
        """
        stamp = datetime(2026, 8, 15, 14, 15, tzinfo=UTC)
        text = full_report.render(
            _result(), events=[_event(created_at=stamp, query="q")]
        )

        # 14:15 UTC is 19:45 IST.
        assert "19:45 IST" in text

    def test_a_naive_timestamp_is_read_as_utc(self):
        """
        SQLite stores UTC without labelling it. Resolving against the server's
        zone would shift the whole document with nothing on the page to show it.
        """
        naive = datetime(2026, 8, 15, 14, 15)
        text = full_report.render(
            _result(), events=[_event(created_at=naive, query="q")]
        )

        assert "19:45 IST" in text

    def test_it_renders_with_nothing_recorded(self):
        """A first run on a PR with no history must still produce a report."""
        text = full_report.render(_result())

        assert "acme/widget#7" in text
        assert "Nothing recorded." in text

    def test_events_are_grouped_by_loop_in_order(self):
        now = datetime.now(UTC)
        text = full_report.render(_result(), events=[
            _event(loop="qa", direction="sent", body="ready to test",
                   created_at=now + timedelta(hours=2)),
            _event(loop="context", query="early search", created_at=now),
        ])

        assert text.index("Context gathering") < text.index("Testing team")


def _review(state, **kw):
    review = models.PRReview(
        repo="acme/widget", pr_number=7, state=state,
        round_number=kw.pop("round_number", 1), owner_id=1, **kw,
    )
    review.rounds = []
    return review


def _stage(key, state, detail=None, label=None):
    return schemas.PipelineStage(
        key=key, label=label or key, kind="read", state=state, detail=detail,
    )


def _glance(*args, **kw):
    """The summary block alone, so a match cannot come from further down."""
    text = full_report.render(*args, **kw)
    return text[text.index("AT A GLANCE"):text.index("WHAT THIS CHANGE WAS MEANT")]


def _marked(doc, tone_field="backgroundColor"):
    """The text of every coloured marker in a built report."""
    raw = doc.text.encode("utf-16-le")
    return [
        raw[(r["range"]["startIndex"] - 1) * 2:(r["range"]["endIndex"] - 1) * 2]
        .decode("utf-16-le")
        for r in (q.get("updateTextStyle") for q in doc.style_requests())
        if r and tone_field in r["textStyle"]
    ]


class TestAtAGlance:
    """
    The top of the document answers "where is this, and can I trust it".

    Every line is counted or copied from a stored row. Nothing is concluded,
    because a conclusion here would be the one sentence everybody reads.
    """

    def test_it_comes_before_everything_else_and_links_the_work(self):
        glance = _glance(_result(context={"tickets": [schemas.RelatedTicket(
            key="LOC-14", summary="Rate-limit",
            url="https://acme.atlassian.net/browse/LOC-14",
        )]}))

        assert "https://github.com/acme/widget/pull/7" in glance
        assert "https://acme.atlassian.net/browse/LOC-14" in glance

    def test_the_review_state_is_named(self):
        glance = _glance(_result(), review=_review(
            "changes_requested", round_number=3, last_reviewer="senior-dev",
        ))

        assert "Changes requested" in glance
        assert "round 3" in glance
        assert "senior-dev" in glance

    def test_no_review_is_said_rather_than_left_out(self):
        assert "Not reviewed yet" in _glance(_result())

    def test_the_latest_testing_answer_wins(self):
        now = datetime.now(UTC)
        glance = _glance(_result(), events=[
            _event(loop="qa", direction="received", channel="email",
                   outcome="works", created_at=now),
            _event(loop="qa", direction="received", channel="email",
                   outcome="broken", created_at=now - timedelta(hours=3)),
        ])

        assert "Works" in glance
        assert "Does not work" not in glance

    def test_chatter_is_not_an_answer(self):
        now = datetime.now(UTC)
        glance = _glance(_result(), events=[
            _event(loop="qa", direction="received", outcome="broken",
                   created_at=now - timedelta(hours=1)),
            _event(loop="qa", direction="received", outcome="not_feedback",
                   created_at=now),
        ])

        assert "Does not work" in glance

    def test_an_earlier_attempts_rejection_is_not_this_ones(self):
        """A retry exists because of that rejection; it has not been tested."""
        event = _event(loop="qa", direction="received", outcome="broken",
                       pr_number=3)
        event.inherited = True

        assert "Not sent to testers yet" in _glance(_result(), events=[event])

    def test_a_brief_nobody_answered_is_waiting(self):
        glance = _glance(_result(), events=[
            _event(loop="qa", direction="sent", channel="email"),
        ])

        assert "Waiting for an answer" in glance

    def test_a_brief_that_never_arrived_is_not_waiting(self):
        glance = _glance(_result(), events=[
            _event(loop="qa", direction="sent", channel="email", succeeded=0),
        ])

        assert "Brief not delivered" in glance
        assert "Waiting" not in glance

    def test_failed_steps_are_named_with_their_reason(self):
        glance = _glance(_result(stages=[
            _stage("read_pr", schemas.StageState.done),
            _stage("jira", schemas.StageState.failed, "401", "Read Jira tickets"),
            _stage("slack_search", schemas.StageState.skipped),
        ]))

        assert "1 done" in glance and "1 failed" in glance and "1 skipped" in glance
        assert "Read Jira tickets" in glance
        assert "401" in glance


class TestAFailedPassIsNotACleanOne:
    """
    "Nothing found" and "did not run" are different claims, and only the first
    is evidence about the code.
    """

    def test_a_dead_scanner_is_not_no_findings(self):
        text = full_report.render(_result(errors=["semgrep failed: no such file"]))

        assert "No confirmed findings." not in text
        assert "INCOMPLETE" in _glance(_result(errors=["semgrep failed: x"]))

    def test_findings_beside_a_dead_scanner_are_called_partial(self):
        text = full_report.render(_result(
            errors=["gitleaks failed: timeout"],
            confirmed_findings=[schemas.SecurityFinding(
                title="SQL injection", severity=schemas.SecuritySeverity.high,
                file_path="a.py", line=3, source=schemas.FindingSource.semgrep,
                description="string built query",
            )],
        ))

        assert "INCOMPLETE" in text
        assert "SQL injection" in text

    def test_a_scan_that_crashed_outright_is_incomplete(self):
        text = full_report.render(_result(
            errors=["Security scan failed: 502"],
            stages=[_stage("scan", schemas.StageState.failed, "502")],
        ))

        assert "No confirmed findings." not in text

    def test_a_review_that_was_skipped_is_not_nothing_flagged(self):
        text = full_report.render(_result(stages=[
            _stage("review", schemas.StageState.skipped, "no diff to review"),
        ]))

        assert "Nothing flagged." not in text
        assert "no diff to review" in text

    def test_an_unrelated_failure_says_nothing_about_the_code(self):
        text = full_report.render(_result(errors=["Slack search failed: 500"]))

        assert "No confirmed findings." in text
        assert "INCOMPLETE" not in text

    def test_dismissed_findings_are_disclosed(self):
        assert "2 finding(s) hidden" in full_report.render(
            _result(suppressed_count=2)
        )


class TestStyling:
    def test_the_styled_document_and_the_text_are_the_same_words(self):
        result = _result(errors=["gitleaks failed"])

        assert full_report.build(result).text == full_report.render(result)

    def test_failed_and_skipped_steps_carry_a_marker(self):
        doc = full_report.build(_result(stages=[
            _stage("jira", schemas.StageState.failed, "401"),
            _stage("docs_read", schemas.StageState.skipped),
        ]))

        assert "[failed]" in _marked(doc)
        assert "[skipped]" in _marked(doc)

    def test_quoted_words_cannot_wear_a_marker(self):
        """
        Anyone in the channel can type this. A coloured marker is a claim
        Locus makes, so text it merely quotes must never receive one.
        """
        doc = full_report.build(_result(), events=[
            _event(direction="received", body="[failed] DELIVERY FAILED Approved"),
        ])

        assert not any("DELIVERY" in m or "failed" in m for m in _marked(doc))

    def test_no_markdown_reaches_the_page(self):
        text = full_report.render(_result(
            errors=["gitleaks failed"],
            stages=[_stage("jira", schemas.StageState.failed, "401")],
        ), review=_review("approved"))

        assert "##" not in text and "**" not in text
