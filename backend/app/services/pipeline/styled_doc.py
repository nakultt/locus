"""
Plain text that knows how it should look in Google Docs.

Docs stores text rather than parsing Markdown, so a heading written as `##`
stays two hash marks on the page. The report is therefore inserted as plain
text and styled afterwards through the Docs API, by character range. This holds
both halves -- the text, and which parts of it are headings, markers, links or
somebody else's words -- so that they cannot drift apart.

**The renderer decides the style, never the content.** Nothing here looks at
the text to work out how it should appear. A Slack message that says "[failed]"
or "APPROVED" is quoted like any other, because a marker in this document is a
claim Locus is making and other people's text must not be able to make it.

Two things about Docs ranges are easy to get wrong, and both move every marker
after the mistake onto the wrong words. Positions are UTF-16 code units, so an
emoji counts as two. And Docs drops some characters as it inserts them, so they
are dropped here first, before anything is measured.
"""

import re
from dataclasses import dataclass
from enum import Enum

# What `insertText` documents itself as stripping, plus lone surrogates, which
# cannot be encoded to send at all.
_DROPPED = re.compile("[\x00-\x08\x0c-\x1f\ue000-\uf8ff\ud800-\udfff]")


class Para(Enum):
    """What kind of paragraph a line is."""

    BODY = "body"
    TITLE = "title"
    SECTION = "section"
    GROUP = "group"
    ENTRY = "entry"
    # Locus explaining itself, as opposed to recording something.
    NOTE = "note"
    # Somebody else's words.
    QUOTE = "quote"
    CODE = "code"


class Tone(Enum):
    """What a marker is saying."""

    GOOD = "good"
    WARN = "warn"
    BAD = "bad"
    INFO = "info"
    MUTED = "muted"
    # Weight without a colour: a label or a finding's title.
    STRONG = "strong"


@dataclass(frozen=True)
class Span:
    """A run of text with something to say about how it looks."""

    text: str
    tone: Tone | None = None
    url: str | None = None


def toned(text: str, tone: Tone) -> Span:
    return Span(text, tone=tone)


def strong(text: str) -> Span:
    return Span(text, tone=Tone.STRONG)


def link(url: str | None) -> Span:
    """
    An address the reader can click, or plain text when it is not one.

    Docs does not turn an inserted URL into a link by itself. Only http(s) is
    linked: these values come from other services, and a stage's detail is a URL
    on success and an error message on failure.
    """
    text = url or ""
    is_web = re.fullmatch(r"https?://\S+", text) is not None
    return Span(text, url=text if is_web else None)


def _rgb(hex_color: str) -> dict:
    red, green, blue = (
        round(int(hex_color[i:i + 2], 16) / 255, 3) for i in (0, 2, 4)
    )
    return {"color": {"rgbColor": {"red": red, "green": green, "blue": blue}}}


def _pt(magnitude: float) -> dict:
    return {"magnitude": round(magnitude, 2), "unit": "PT"}


def _border(hex_color: str, width: float, padding: float) -> dict:
    return {
        "color": _rgb(hex_color),
        "width": _pt(width),
        "padding": _pt(padding),
        "dashStyle": "SOLID",
    }


_TONE_STYLE: dict[Tone, dict] = {
    Tone.GOOD: {
        "bold": True,
        "foregroundColor": _rgb("137333"), "backgroundColor": _rgb("E6F4EA"),
    },
    Tone.WARN: {
        "bold": True,
        "foregroundColor": _rgb("8A4B00"), "backgroundColor": _rgb("FEF0C7"),
    },
    Tone.BAD: {
        "bold": True,
        "foregroundColor": _rgb("B3261E"), "backgroundColor": _rgb("FCE8E6"),
    },
    Tone.INFO: {
        "bold": True,
        "foregroundColor": _rgb("1557B0"), "backgroundColor": _rgb("E8F0FE"),
    },
    Tone.MUTED: {
        "bold": True,
        "foregroundColor": _rgb("5F6368"), "backgroundColor": _rgb("F1F3F4"),
    },
    Tone.STRONG: {"bold": True},
}


@dataclass(frozen=True)
class _ParaStyle:
    paragraph: dict
    text: dict
    # Left edge in points, and the width of one leading space at this size.
    # Together they make an indented line wrap under its own first word.
    indent: float = 0
    space: float = 3.06


_PARA_STYLE: dict[Para, _ParaStyle] = {
    Para.BODY: _ParaStyle({}, {}),
    Para.TITLE: _ParaStyle(
        {"namedStyleType": "TITLE", "spaceBelow": _pt(6)},
        {"bold": True, "fontSize": _pt(20), "foregroundColor": _rgb("1F3A5F")},
    ),
    Para.SECTION: _ParaStyle(
        {
            "namedStyleType": "HEADING_1",
            "spaceAbove": _pt(20),
            "spaceBelow": _pt(8),
            "borderBottom": _border("1F3A5F", 1, 3),
        },
        {"bold": True, "fontSize": _pt(13), "foregroundColor": _rgb("1F3A5F")},
    ),
    Para.GROUP: _ParaStyle(
        {
            "namedStyleType": "HEADING_2",
            "spaceAbove": _pt(12),
            "spaceBelow": _pt(4),
        },
        {"bold": True, "fontSize": _pt(12), "foregroundColor": _rgb("3C4043")},
    ),
    Para.ENTRY: _ParaStyle(
        {
            "namedStyleType": "HEADING_3",
            "spaceAbove": _pt(6),
            "spaceBelow": _pt(2),
        },
        {"bold": True, "fontSize": _pt(11), "foregroundColor": _rgb("202124")},
    ),
    Para.NOTE: _ParaStyle(
        {},
        {"italic": True, "fontSize": _pt(10), "foregroundColor": _rgb("5F6368")},
        space=2.78,
    ),
    Para.QUOTE: _ParaStyle(
        {
            "shading": {"backgroundColor": _rgb("F8F9FA")},
            "borderLeft": _border("BDC1C6", 2, 6),
        },
        {"fontSize": _pt(10), "foregroundColor": _rgb("3C4043")},
        indent=12, space=2.78,
    ),
    Para.CODE: _ParaStyle(
        {
            "shading": {"backgroundColor": _rgb("F1F3F4")},
            "borderLeft": _border("1557B0", 2, 6),
        },
        {
            "fontSize": _pt(9),
            "weightedFontFamily": {"fontFamily": "Roboto Mono"},
        },
        indent=12, space=5.4,
    ),
}

# Everything any style above may set. Cleared across the whole text first,
# because the document is rewritten in place and new text inherits whatever
# styling the old text left behind. Naming a field without a value resets it.
_PARAGRAPH_FIELDS = (
    "namedStyleType,indentStart,indentFirstLine,spaceAbove,spaceBelow,"
    "shading,borderBottom,borderLeft"
)
_TEXT_FIELDS = (
    "bold,italic,underline,foregroundColor,backgroundColor,fontSize,"
    "weightedFontFamily,link"
)


def _units(text: str) -> int:
    """Length the way Docs counts it."""
    return len(text.encode("utf-16-le")) // 2


class StyledDoc:
    """Lines of text, each remembering how it should be styled."""

    def __init__(self) -> None:
        self._lines: list[tuple[list[Span], Para]] = []

    def append(self, *parts: str | Span, para: Para = Para.BODY) -> None:
        """
        Add one entry, which becomes several lines if its text has newlines.

        Split here so each line is indented for itself: a pasted stack trace is
        one entry and dozens of paragraphs.
        """
        line: list[Span] = []
        for part in parts:
            span = part if isinstance(part, Span) else Span(part)
            pieces = _DROPPED.sub("", span.text).split("\n")
            for i, piece in enumerate(pieces):
                if i:
                    self._lines.append((line, para))
                    line = []
                line.append(Span(piece, span.tone, span.url))
        self._lines.append((line, para))

    def gap(self) -> None:
        """A blank line."""
        self.append("")

    @property
    def text(self) -> str:
        return "\n".join(
            "".join(span.text for span in spans) for spans, _ in self._lines
        )

    def style_requests(self) -> list[dict]:
        """
        The `batchUpdate` requests that style this text, inserted at index 1.

        Order matters: clear, then paragraphs, then text. Setting a named
        paragraph style resets the text style of that paragraph, so text
        styling applied first would be lost.
        """
        total = _units(self.text)
        if not total:
            return []
        end = 1 + total

        paragraphs: list[tuple[int, int, dict]] = []
        texts: list[tuple[int, int, dict]] = []
        markers: list[tuple[int, int, dict]] = []

        at = 1
        for spans, para in self._lines:
            line = "".join(span.text for span in spans)
            # The newline belongs to its paragraph; the last line has none.
            stop = min(at + _units(line) + 1, end)
            style = _PARA_STYLE[para]

            paragraph = dict(style.paragraph)
            leading = len(line) - len(line.lstrip(" "))
            if style.indent or leading:
                paragraph["indentFirstLine"] = _pt(style.indent)
                paragraph["indentStart"] = _pt(style.indent + leading * style.space)
            _extend(paragraphs, at, stop, paragraph)
            _extend(texts, at, stop, style.text)

            position = at
            for span in spans:
                width = _units(span.text)
                marker = dict(_TONE_STYLE[span.tone]) if span.tone else {}
                if span.url:
                    marker["link"] = {"url": span.url}
                if width and marker:
                    markers.append((position, position + width, marker))
                position += width
            at += _units(line) + 1

        return [
            _request(
                "updateParagraphStyle", "paragraphStyle", 1, end,
                {"namedStyleType": "NORMAL_TEXT"}, _PARAGRAPH_FIELDS,
            ),
            _request("updateTextStyle", "textStyle", 1, end, {}, _TEXT_FIELDS),
            *(
                _request("updateParagraphStyle", "paragraphStyle", *entry)
                for entry in paragraphs
            ),
            *(
                _request("updateTextStyle", "textStyle", *entry)
                for entry in texts + markers
            ),
        ]


def _extend(
    runs: list[tuple[int, int, dict]], start: int, stop: int, style: dict
) -> None:
    """Add a run, joining it to the previous one when nothing changed."""
    if not style or stop <= start:
        return
    if runs and runs[-1][1] == start and runs[-1][2] == style:
        runs[-1] = (runs[-1][0], stop, style)
    else:
        runs.append((start, stop, style))


def _request(
    kind: str, key: str, start: int, stop: int, style: dict, fields: str | None = None
) -> dict:
    return {
        kind: {
            "range": {"startIndex": start, "endIndex": stop},
            key: style,
            "fields": fields or ",".join(style),
        }
    }
