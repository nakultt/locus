"""
What GitHub knows about deployments.

Read-only: Locus starts no deployment itself. Every function raises when GitHub
does not answer, because a failed read and "nothing is deployed" must not look
the same to the caller.
"""

import re

import httpx

from app.services.integrations.github_pr import GITHUB_API_BASE, build_headers

# The end of a log is where the reason is.
LOG_TAIL = 4000

# Colour codes, which reach the agent as noise around the line it needs.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


async def _get(token: str, path: str, **params) -> httpx.Response:
    # A job log answers with a redirect to where it is stored; httpx drops the
    # token when the host changes.
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}{path}", headers=build_headers(token), params=params or None
        )
        response.raise_for_status()
        return response


async def _json(token: str, path: str, **params):
    return (await _get(token, path, **params)).json()


async def _text(token: str, path: str) -> str:
    return (await _get(token, path)).text


async def deployments(token: str, repo: str, environment: str) -> list[dict]:
    """The newest deployments to one environment, newest first."""
    found = await _json(
        token, f"/repos/{repo}/deployments", environment=environment, per_page=10
    )
    if not isinstance(found, list):
        raise RuntimeError("GitHub sent deployments that are not a list")
    return found


async def deployment_status(token: str, repo: str, deployment_id: int) -> dict:
    """How a deployment stands now, empty when nothing has been said of it."""
    found = await _json(
        token, f"/repos/{repo}/deployments/{deployment_id}/statuses", per_page=1
    )
    return (found[0] if found else None) or {}


async def contains(token: str, repo: str, commit: str, version: str) -> bool:
    """Whether `version` was made from `commit`, and so holds it."""
    if commit == version:
        return True
    found = await _json(token, f"/repos/{repo}/compare/{commit}...{version}")
    return found.get("status") in ("ahead", "identical")


async def changed_paths(token: str, repo: str, pr_number: int) -> list[str]:
    """The path of every file a pull request touches, removed ones included."""
    paths: list[str] = []
    # GitHub lists at most 3000 files of one pull request.
    for page in range(1, 31):
        entries = await _json(
            token, f"/repos/{repo}/pulls/{pr_number}/files", per_page=100, page=page
        )
        paths.extend(e["filename"] for e in entries if e.get("filename"))
        if len(entries) < 100:
            break
    return paths


async def job_log(token: str, repo: str, job_id: int) -> str:
    """The end of what one job of a workflow printed."""
    log = await _text(token, f"/repos/{repo}/actions/jobs/{job_id}/logs")
    lines = []
    for line in log.splitlines():
        # Each line begins with the time, which only takes up room.
        stamp, found, rest = line.partition("Z ")
        lines.append(rest if found and len(stamp) < 32 else line)
    return _ANSI.sub("", "\n".join(lines)).strip()[-LOG_TAIL:]


async def run_failures(token: str, repo: str, link: str) -> str:
    """What the failing job behind an address printed, when it is a workflow's."""
    job = re.search(r"/job/(\d+)", link)
    if job:
        return await job_log(token, repo, int(job.group(1)))
    run = re.search(r"/actions/runs/(\d+)", link)
    if not run:
        return ""
    jobs = await _json(token, f"/repos/{repo}/actions/runs/{run.group(1)}/jobs")
    failed = next(
        (j for j in jobs.get("jobs") or [] if j.get("conclusion") == "failure"), None
    )
    return await job_log(token, repo, failed["id"]) if failed else ""
