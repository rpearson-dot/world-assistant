"""A room can be merged into another: Home Assistant has two areas for what is one room, so World Assistant treats the
first as part of the second (its devices and sensors count for the second; Home Assistant is not changed).

Revision ID: 0088
Revises: 0087
Create Date: 2026-12-03
"""

from alembic import op

revision = "0088"
down_revision = "0087"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE room ADD COLUMN IF NOT EXISTS merged_into text")


def downgrade() -> None:
    op.execute("ALTER TABLE room DROP COLUMN IF EXISTS merged_into")
