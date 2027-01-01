"""
Which recorded errors mean an analysis pass did not finish.

Shared by the PR comment and the written report, because both have to make the
same distinction: a pass that failed is not a pass that found nothing, and only
the second is evidence about the code. Two copies of this list would let one of
them print a clean result the other knows to be incomplete.

Matched on the prefix each pass writes, so a pass that forgets to register here
still shows up in the general notes rather than being silently attributed to
the wrong section.
"""

SECURITY_ERROR_PREFIXES = (
    "semgrep",
    "gitleaks",
    "llm review",
    # The whole scan raised, or there were no file contents to give Semgrep.
    "security scan failed",
    "could not fetch changed files",
)
REVIEW_ERROR_PREFIXES = ("code review",)


def errors_for(errors: list[str], prefixes: tuple[str, ...]) -> list[str]:
    return [e for e in errors if e.lower().startswith(prefixes)]
