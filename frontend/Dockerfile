# Built from the repo root: the workspace's lockfile lives there.
FROM oven/bun:1.4.0

WORKDIR /app

COPY package.json bun.lock bunfig.toml ./
COPY frontend/package.json frontend/
RUN bun install --frozen-lockfile

COPY frontend frontend

# Next compiles this into the browser bundle, so changing it needs a rebuild.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_TELEMETRY_DISABLED=1

WORKDIR /app/frontend
# Owned by the runtime user, because `next start` writes its cache there.
RUN bun --bun run build && chown -R bun:bun .next

USER bun
EXPOSE 3000
CMD ["bun", "--bun", "run", "start", "-H", "0.0.0.0", "-p", "3000"]
