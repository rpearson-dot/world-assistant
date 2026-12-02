"""Rooms: a comfortable range (low and high, either may be empty) that the air conditioners keep a room in, and an optional
time it must be in range by; and the shadow log of when the plan would have started them to get there.

Revision ID: 0084
Revises: 0083
Create Date: 2026-12-02
"""

from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE room ADD COLUMN comfort_low_c double precision, ADD COLUMN comfort_high_c double precision, ADD COLUMN comfort_by text")
    op.execute("""
        CREATE TABLE room_preheat_log (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(),
          area_id text NOT NULL, by_at timestamptz NOT NULL, target_c double precision NOT NULL, room_c double precision,
          rate_c_per_h double precision, rate_assumed boolean NOT NULL DEFAULT true, start_at timestamptz NOT NULL,
          units text NOT NULL DEFAULT '', note text NOT NULL DEFAULT '', UNIQUE (area_id, by_at)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS room_preheat_log")
    op.execute("ALTER TABLE room DROP COLUMN IF EXISTS comfort_by, DROP COLUMN IF EXISTS comfort_high_c, DROP COLUMN IF EXISTS comfort_low_c")
