"""What each Home Assistant sensor used for the whole-house temperature read, kept for two weeks, so a sensor that goes
offline can be stood in for by what it usually reads at that hour.

Revision ID: 0074
Revises: 0073
Create Date: 2026-11-29
"""

from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE house_sensor_reading (
          entity text NOT NULL,
          at timestamptz NOT NULL,
          c double precision NOT NULL,
          PRIMARY KEY (entity, at)
        )"""
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS house_sensor_reading")
