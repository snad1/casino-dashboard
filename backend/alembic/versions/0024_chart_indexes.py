"""Indexes for the day windows of analytics, the per-account balance chart and the 1 s chart.

`bets` is a hypertable with compressed chunks, so its index is built one chunk per
transaction: the bot's ingest keeps writing while it builds, and no chunk stays locked for
the whole build.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_sessions_service_started", "sessions", ["service", "started_at"])
    op.create_index(
        "ix_sessions_service_lane_started", "sessions", ["service", "lane", "started_at"]
    )
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_bets_service_ts ON bets (service, ts)"
            " WITH (timescaledb.transaction_per_chunk)"
        )


def downgrade() -> None:
    op.drop_index("ix_bets_service_ts", table_name="bets")
    op.drop_index("ix_sessions_service_lane_started", table_name="sessions")
    op.drop_index("ix_sessions_service_started", table_name="sessions")
