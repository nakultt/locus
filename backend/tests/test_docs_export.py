"""
Writing the report to Google Docs.

The styling is decoration on a record people rely on, so the rule here is that
it can never cost the record: a styling request Docs refuses leaves a plain
document, not yesterday's one.
"""

import json

import httpx
import pytest

from app import schemas
from app.services.pipeline import pr_agent
from app.services.pipeline.styled_doc import Para, StyledDoc

DOC = "https://docs.google.com/document/d/doc-1/edit"


@pytest.fixture
def google(monkeypatch):
    """Google Docs, as a responder that records every batch it is sent."""

    class Google:
        batches: list[list[dict]] = []
        refuse_styles_with: int | None = None
        refuse_all_with: int | None = None

        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(
                    200, json={"body": {"content": [{"endIndex": 42}]}}
                )
            if not request.url.path.endswith(":batchUpdate"):
                return httpx.Response(200, json={"documentId": "doc-1"})

            requests = json.loads(request.content)["requests"]
            self.batches.append(requests)
            styled = any("updateTextStyle" in r for r in requests)
            if self.refuse_all_with:
                return httpx.Response(self.refuse_all_with, text="refused")
            if styled and self.refuse_styles_with:
                return httpx.Response(self.refuse_styles_with, text="bad range")
            return httpx.Response(200, json={})

    responder = Google()
    responder.batches = []
    original = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(responder)
        return original(*args, **kwargs)

    async def token(*args, **kwargs):
        return "t"

    monkeypatch.setattr(pr_agent.httpx, "AsyncClient", factory)
    monkeypatch.setattr(pr_agent.google_auth, "valid_access_token", token)
    return responder


@pytest.fixture
def existing(monkeypatch):
    """A work item that already has its document."""

    class Row:
        document_id = "doc-1"

    monkeypatch.setattr(
        pr_agent.report_sync, "find_report", lambda *a, **k: Row()
    )


def _result():
    return schemas.PRAnalysisResult(context=schemas.PRContext(
        repo="acme/widget", pr_number=7, title="Restructure the page",
        author="dev", url="https://github.com/acme/widget/pull/7",
    ))


def _kinds(batch):
    return [next(iter(request)) for request in batch]


@pytest.mark.asyncio
async def test_a_rewrite_replaces_the_text_and_styles_it_in_one_batch(
    google, existing
):
    """One batch is atomic: nobody opens a half-written or unstyled document."""
    url = await pr_agent.export_to_google_doc(_result(), {}, db=object(), user_id=1)

    assert url == DOC
    (batch,) = google.batches
    assert _kinds(batch)[:2] == ["deleteContentRange", "insertText"]
    assert "updateParagraphStyle" in _kinds(batch)
    assert "updateTextStyle" in _kinds(batch)


@pytest.mark.asyncio
async def test_refused_styling_still_writes_the_record(google, existing):
    google.refuse_styles_with = 400

    url = await pr_agent.export_to_google_doc(_result(), {}, db=object(), user_id=1)

    assert url == DOC
    assert _kinds(google.batches[-1]) == ["deleteContentRange", "insertText"]


@pytest.mark.asyncio
async def test_an_outage_is_reported_and_not_retried_as_a_styling_problem(
    google, existing
):
    google.refuse_all_with = 503

    with pytest.raises(RuntimeError, match="503"):
        await pr_agent.export_to_google_doc(_result(), {}, db=object(), user_id=1)
    assert len(google.batches) == 1


@pytest.mark.asyncio
async def test_a_first_export_is_styled_too(google):
    url = await pr_agent.export_to_google_doc(_result(), {})

    assert url == DOC
    (batch,) = google.batches
    assert _kinds(batch)[0] == "insertText"
    assert "updateTextStyle" in _kinds(batch)


@pytest.mark.asyncio
async def test_a_ticket_document_is_styled(google):
    body = StyledDoc()
    body.append("LOC-14", para=Para.TITLE)

    assert await pr_agent.create_google_doc({}, title="LOC-14", body=body) == "doc-1"
    (batch,) = google.batches
    assert batch[0]["insertText"]["text"] == "LOC-14"
    assert "updateTextStyle" in _kinds(batch)
