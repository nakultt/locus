# The whole backend: the HTTP surface and the five background loops.
FROM python:3.13-slim

# git is what the authoring workspace checks shell out to.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv

RUN useradd --create-home --uid 1000 locus
WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
# `security` brings Semgrep: without it the confirmed half of the scan is skipped.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra security --no-cache

COPY main.py ./
COPY app ./app
COPY migrations ./migrations

USER locus
EXPOSE 8000

# The venv's interpreter, not `uv run`, which would re-resolve at every start.
CMD [".venv/bin/python", "main.py"]
