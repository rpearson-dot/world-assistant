"""Ecodan: the zones and extra state on each reading, and the unit's own latest record (for the capabilities view).

Revision ID: 0069
Revises: 0068
Create Date: 2026-11-28
"""

from alembic import op

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ecodan_reading ADD COLUMN detail jsonb")
    op.execute("""
        CREATE TABLE ecodan_device (
          device text PRIMARY KEY,
          name text,
          updated timestamptz NOT NULL,
          payload jsonb NOT NULL
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ecodan_device")
    op.execute("ALTER TABLE ecodan_reading DROP COLUMN IF EXISTS detail")
