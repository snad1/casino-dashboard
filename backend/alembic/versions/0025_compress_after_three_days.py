"""Compress bet chunks after 3 days instead of 7.

The bot purges its own bets after 3 days, so ingest never writes into an older chunk again and
compressing it sooner only saves disk.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _compress_after(interval: str) -> None:
    op.execute("SELECT remove_compression_policy('bets', if_exists => true)")
    op.execute(f"SELECT add_compression_policy('bets', INTERVAL '{interval}')")


def upgrade() -> None:
    _compress_after("3 days")


def downgrade() -> None:
    _compress_after("7 days")
