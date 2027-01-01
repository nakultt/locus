# Locus pitch deck

`Locus-pitch-deck.pdf` is the version to share: GitHub opens it in the browser.
`Locus-pitch-deck.pptx` is the editable version. 18 slides, 16:9, speaker notes on every slide.

`Locus-hackathon.pptx` and the images in `assets/` are the older August 2026 deck. Its numbers are out of date.

## Regenerate

```bash
cd src
npm install pptxgenjs
node build.js
```

Then export the PDF from PowerPoint. `src/numbers.json` holds the counted figures,
`theme.js` the colours and fonts, `lib.js` the shared slide parts.

## Where the claims come from

| Claim | Source |
|---|---|
| 1,159 automated tests | `uv run pytest tests/`, all passed on 1 January 2027 |
| 66 endpoints, 22 tables, 5 background loops | `@router.*` decorators, `app/models.py` and `app/main.py` |
| 3 coding agents | OpenCode, Claude Code and Codex drivers |
| 2 full live runs, and 5 of 5 top-priority review findings false | `CLAUDE.md` |
| Review waiting times, time lost | [Atlassian AI SDLC Index](https://www.atlassian.com/ai-sdlc-index), August to October 2026 |
| Comparison table | Public documentation of GitHub Copilot and Devin, read on 31 December 2026, and of Claude Code, Codex and Antigravity, read on 1 January 2027 |
| Messages to the reviewer, testers and DevOps (shortened) | `format_review_notification` and `format_merge_gate` in `review_flow.py`, `post_qa_thread` in `merge_actions.py` |
| Amazon Bedrock is built | `backend/app/services/chat/llm.py`; not yet run with a live key |

The product screenshots are the real app running with sample tickets. No time saving is claimed,
because none has been measured with a real team. Jira, Linear and Amazon Bedrock have not been run
live. Automatic pick-up of a newly assigned ticket was added after the two live runs, so it is
covered by tests only. Hosting on ECS, RDS and CloudWatch is planned, not built.
