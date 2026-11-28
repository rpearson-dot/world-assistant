"""Energy by the hour for each part of the house's energy flow (solar, grid in and out, battery in and out, the house,
the car, the heat pump), from Home Assistant's long-term statistics.

Revision ID: 0070
Revises: 0069
Create Date: 2026-11-28
"""

from alembic import op

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE energy_hour (
          hour timestamptz NOT NULL,
          key text NOT NULL,
          kwh double precision NOT NULL,
          PRIMARY KEY (hour, key)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS energy_hour")
