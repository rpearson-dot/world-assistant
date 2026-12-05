"""Heat pump and thermostat readings: an index by device and time, for "each device's newest reading".

These were found by reading the whole table (only `at` was indexed), on every Home Assistant run, planner tick and page
load. The queries now step from one device to the next, which needs (device, at).

Revision ID: 0091
Revises: 0090
Create Date: 2026-12-05
"""

from alembic import op

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("ecodan_reading", "nest_reading"):
        op.execute(
            f"DO $$ BEGIN IF to_regclass('{table}') IS NOT NULL THEN "
            f"CREATE INDEX IF NOT EXISTS ix_{table}_device_at ON {table} (device, at); END IF; END $$"
        )


def downgrade() -> None:
    for table in ("ecodan_reading", "nest_reading"):
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_device_at")
