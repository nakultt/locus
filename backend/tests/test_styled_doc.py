"""
Styling a Google Doc whose text stays plain.

The report is inserted as plain text and then styled by character range, so
everything here is about the ranges. Docs counts in UTF-16 code units and drops
some characters on insert; getting either wrong puts a red "failed" marker on
the wrong words, which is worse than no marker at all.
"""

import pytest

from app.services.pipeline.styled_doc import Para, StyledDoc, Tone, link, toned


def _slice(doc: StyledDoc, range_: dict) -> str:
    """The text a Docs range covers, read the way Docs counts it."""
    raw = doc.text.encode("utf-16-le")
    return raw[(range_["startIndex"] - 1) * 2:(range_["endIndex"] - 1) * 2].decode(
        "utf-16-le"
    )


def _text_styles(doc: StyledDoc, field: str) -> list[tuple[str, dict]]:
    return [
        (_slice(doc, r["updateTextStyle"]["range"]), r["updateTextStyle"]["textStyle"])
        for r in doc.style_requests()
        if "updateTextStyle" in r and field in r["updateTextStyle"]["textStyle"]
    ]


def _paragraphs(doc: StyledDoc, field: str) -> list[tuple[str, dict]]:
    return [
        (
            _slice(doc, r["updateParagraphStyle"]["range"]),
            r["updateParagraphStyle"]["paragraphStyle"],
        )
        for r in doc.style_requests()
        if "updateParagraphStyle" in r
        and field in r["updateParagraphStyle"]["paragraphStyle"]
    ]


class TestText:
    def test_the_text_is_the_lines_joined_with_nothing_added(self):
        doc = StyledDoc()
        doc.append("Title", para=Para.TITLE)
        doc.append("state: ", toned("approved", Tone.GOOD))

        assert doc.text == "Title\nstate: approved"

    def test_characters_docs_drops_are_dropped_first(self):
        """Docs strips these on insert, which would shift every later range."""
        doc = StyledDoc()
        doc.append("a\x00b\r\nc\ue000d")
        doc.append(toned("failed", Tone.BAD))

        assert doc.text == "ab\ncd\nfailed"
        assert [t for t, _ in _text_styles(doc, "backgroundColor")] == ["failed"]


class TestRanges:
    def test_an_emoji_before_a_marker_does_not_move_it(self):
        """An emoji is one Python character and two Docs index positions."""
        doc = StyledDoc()
        doc.append("🔴🔴 shipped ", toned("failed", Tone.BAD), " later")

        assert [t for t, _ in _text_styles(doc, "backgroundColor")] == ["failed"]

    def test_every_range_is_inside_the_inserted_text_and_not_empty(self):
        """Docs rejects the whole batch over one bad range."""
        doc = StyledDoc()
        doc.append("", para=Para.QUOTE)
        doc.append("x", toned("", Tone.BAD), para=Para.SECTION)
        doc.append("")
        doc.append("", para=Para.NOTE)

        end = 1 + len(doc.text)
        for request in doc.style_requests():
            (body,) = request.values()
            assert 1 <= body["range"]["startIndex"] < body["range"]["endIndex"] <= end

    def test_an_empty_document_has_nothing_to_style(self):
        assert StyledDoc().style_requests() == []

    def test_old_styling_is_cleared_before_any_is_applied(self):
        """
        The document is rewritten in place and inserted text inherits the style
        already there, so last round's red would bleed into this round's text.
        """
        doc = StyledDoc()
        doc.append("plain")
        doc.append("Heading", para=Para.SECTION)

        first, second = doc.style_requests()[:2]

        assert _slice(doc, first["updateParagraphStyle"]["range"]) == doc.text
        assert "namedStyleType" in first["updateParagraphStyle"]["fields"]
        assert _slice(doc, second["updateTextStyle"]["range"]) == doc.text
        assert second["updateTextStyle"]["textStyle"] == {}
        assert "backgroundColor" in second["updateTextStyle"]["fields"]

    def test_neighbouring_paragraphs_of_one_kind_share_a_request(self):
        doc = StyledDoc()
        for line in ("one", "two", "three"):
            doc.append(line, para=Para.QUOTE)

        assert [t for t, _ in _paragraphs(doc, "shading")] == ["one\ntwo\nthree"]


class TestStyles:
    def test_sections_are_real_headings(self):
        """That is what puts them in the document outline."""
        doc = StyledDoc()
        doc.append("SECURITY", para=Para.SECTION)
        doc.append("body")

        headings = [
            (text, style["namedStyleType"])
            for text, style in _paragraphs(doc, "namedStyleType")
            if style["namedStyleType"] != "NORMAL_TEXT"
        ]
        assert headings == [("SECURITY\n", "HEADING_1")]

    def test_indented_lines_wrap_under_themselves(self):
        doc = StyledDoc()
        doc.append("    a long indented line")

        ((_, style),) = _paragraphs(doc, "indentStart")
        assert style["indentStart"]["magnitude"] > style["indentFirstLine"]["magnitude"]

    def test_a_link_is_clickable(self):
        doc = StyledDoc()
        doc.append("see ", link("https://example.com/pr/1"))

        assert _text_styles(doc, "link") == [
            ("https://example.com/pr/1", {"link": {"url": "https://example.com/pr/1"}})
        ]

    @pytest.mark.parametrize("value", ["", None, "no document returned", "javascript:x"])
    def test_only_web_addresses_become_links(self, value):
        doc = StyledDoc()
        doc.append("x", link(value))

        assert doc.text == f"x{value or ''}"
        assert _text_styles(doc, "link") == []
