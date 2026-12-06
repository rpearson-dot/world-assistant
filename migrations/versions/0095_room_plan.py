"""Rooms: a plan per floor (a picture of it, as drawn in a floor plan app) and the shapes on it that are each room.

Revision ID: 0095
Revises: 0094
Create Date: 2026-12-06
"""

from alembic import op

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE IF NOT EXISTS room_plan (floor text PRIMARY KEY, image bytea NOT NULL, mime text NOT NULL, "
        "width integer NOT NULL, height integer NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"
    )
    op.execute(
        "CREATE TABLE IF NOT EXISTS room_shape (id bigserial PRIMARY KEY, floor text NOT NULL REFERENCES room_plan (floor) ON DELETE CASCADE, "
        "area_id text NOT NULL, points jsonb NOT NULL)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_room_shape_floor ON room_shape (floor)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS room_shape")
    op.execute("DROP TABLE IF EXISTS room_plan")
