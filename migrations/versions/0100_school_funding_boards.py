"""Schools: what each receives for disadvantaged pupils (England's pupil premium, Wales' Pupil Development Grant).

Revision ID: 0100
Revises: 0099
Create Date: 2026-12-14
"""

from alembic import op

revision = "0100"
down_revision = "0099"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE school ADD COLUMN IF NOT EXISTS funding_kind text, ADD COLUMN IF NOT EXISTS funding_year text, "
        "ADD COLUMN IF NOT EXISTS funding_amount numeric, ADD COLUMN IF NOT EXISTS funding_pupils integer"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE school DROP COLUMN IF EXISTS funding_kind, DROP COLUMN IF EXISTS funding_year, "
        "DROP COLUMN IF EXISTS funding_amount, DROP COLUMN IF EXISTS funding_pupils"
    )
