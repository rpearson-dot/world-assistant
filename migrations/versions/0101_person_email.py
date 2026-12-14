"""People: their email addresses (beyond the one Pocket ID gives) and whether they may email Home and life.

Revision ID: 0101
Revises: 0100
Create Date: 2026-12-14
"""

from alembic import op

revision = "0101"
down_revision = "0100"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS person_email (
            person_id uuid NOT NULL REFERENCES person (id) ON DELETE CASCADE,
            address text NOT NULL,
            added_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (person_id, address))"""
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_person_email_address ON person_email (address)")
    op.execute("ALTER TABLE person ADD COLUMN IF NOT EXISTS may_email_household boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE person DROP COLUMN IF EXISTS may_email_household")
    op.execute("DROP TABLE IF EXISTS person_email")
