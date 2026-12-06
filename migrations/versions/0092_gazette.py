"""The Gazette: company and place notices (never notices about people), and when each search was last asked.

Revision ID: 0092
Revises: 0091
Create Date: 2026-12-06
"""

from alembic import op

revision = "0092"
down_revision = "0091"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS gazette_notice (
            id text PRIMARY KEY, code integer NOT NULL, category text, title text, published timestamp,
            excerpt text, url text, kind text NOT NULL, lat double precision, lon double precision,
            org text, kept_at timestamptz NOT NULL DEFAULT now())"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_gazette_notice_org ON gazette_notice (org) WHERE org IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_gazette_notice_point ON gazette_notice (lat, lon) WHERE lat IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_gazette_notice_published ON gazette_notice (published)")
    op.execute("CREATE TABLE IF NOT EXISTS gazette_search (key text PRIMARY KEY, asked_at timestamptz NOT NULL, found integer NOT NULL DEFAULT 0)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS gazette_search")
    op.execute("DROP TABLE IF EXISTS gazette_notice")
