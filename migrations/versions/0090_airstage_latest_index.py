"""Air conditioner readings: an index for "the last good reading of each unit".

The status page reads the newest reading and the newest successful reading of every unit, about two thousand times a
day. With only (unit, at) to go on, Postgres read every row of the table each time (about 200 ms). The query now steps
from unit to unit and takes one row of each, and this partial index covers the successful readings.

Revision ID: 0090
Revises: 0089
Create Date: 2026-12-05
"""

from alembic import op

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_airstage_reading_ok ON airstage_reading (unit, at) WHERE ok"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_airstage_reading_ok")
