"""
Migration: a work item from assignment to production

Creates, through `create_all`: `tracked_tasks`, `task_events`, `releases`,
`agent_inquiries`, `task_parts`, `pull_troubles`, `agent_errands`,
`inbox_notes`, `inbox_marks` and `answered_questions`.

Adds the DevOps and environment columns to `repo_webhooks` and
`pr_agent_defaults`, the new agent switches to `pr_agent_defaults`, `noted` to
`authoring_attempts` and `task_key` to `conversations`.

**What an upgrade switches on is deliberate.** Repairing the agent's own pull
requests is on: it only ever touches work that account already handed to the
agent. Answering colleagues in Slack is off, because it speaks in somebody's
name, and so is splitting a work item without asking.

Idempotent, like every script here. Run from the backend/ directory:

    uv run python migrations/032_tasks_releases_inbox.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect, text  # noqa: E402

from app import models  # noqa: E402,F401  (imported so create_all sees the tables)
from app.core.database import Base, engine  # noqa: E402

ENVIRONMENTS = {
    "devops_slack_channel": ("VARCHAR(255)", None),
    "devops_contacts": ("TEXT", None),
    "staging_environment": ("VARCHAR(255)", None),
    "production_environment": ("VARCHAR(255)", None),
}

# table -> column -> (ddl type, value existing rows should carry)
COLUMNS = {
    "repo_webhooks": ENVIRONMENTS,
    "pr_agent_defaults": {
        **ENVIRONMENTS,
        "auto_start_on_checks": ("INTEGER", 1),
        "auto_start_on_deploy": ("INTEGER", 1),
        "split_without_asking": ("INTEGER", 0),
        "authoring_at_once": ("INTEGER", None),
        "answer_questions": ("INTEGER", 0),
    },
    "authoring_attempts": {"noted": ("INTEGER", 0)},
    "conversations": {"task_key": ("VARCHAR(128)", None)},
}


def main() -> None:
    before = set(inspect(engine).get_table_names())
    # Also what makes a fresh database complete, with nothing left to alter.
    Base.metadata.create_all(bind=engine)
    for name in sorted(set(inspect(engine).get_table_names()) - before):
        print(f"+ {name} (created)")

    with engine.begin() as conn:
        for table, columns in COLUMNS.items():
            existing = {c["name"] for c in inspect(conn).get_columns(table)}
            for name, (ddl_type, backfill) in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl_type}"))
                    print(f"+ {table}.{name}")
                if backfill is not None:
                    # Separate from the ALTER, so that it also repairs a run
                    # that stopped between the two.
                    conn.execute(
                        text(f"UPDATE {table} SET {name} = :v WHERE {name} IS NULL"),
                        {"v": backfill},
                    )

    print("\nMigration complete.")


if __name__ == "__main__":
    main()
