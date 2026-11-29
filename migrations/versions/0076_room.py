"""Rooms: Home Assistant's floors and areas copied into World Assistant, with settings of its own (quiet hours), and
which of World Assistant's devices are in which room, each room's target temperature, a log of radiator valve changes, and each room's temperature kept over time (to learn how each room behaves).

Revision ID: 0076
Revises: 0075
Create Date: 2026-11-29
"""

from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE room (
          area_id text PRIMARY KEY,
          name text NOT NULL,
          floor text,
          level integer,
          quiet jsonb NOT NULL DEFAULT '[]'::jsonb,
          target_c double precision,
          present boolean NOT NULL DEFAULT true,
          updated_at timestamptz NOT NULL DEFAULT now()
        )"""
    )
    op.execute(
        """
        CREATE TABLE room_device (
          identifier text PRIMARY KEY,
          area_id text NOT NULL
        )"""
    )

    op.execute(
        """
        CREATE TABLE valve_change (
          id bigserial PRIMARY KEY,
          at timestamptz NOT NULL DEFAULT now(),
          entity text NOT NULL,
          from_c double precision,
          to_c double precision NOT NULL,
          why text,
          ok boolean NOT NULL,
          detail text
        )"""
    )
    op.execute("CREATE INDEX valve_change_entity_at ON valve_change (entity, at)")
    op.execute(
        """
        CREATE TABLE room_reading (
          area_id text NOT NULL,
          at timestamptz NOT NULL,
          room_c double precision,
          target_c double precision,
          valve_c double precision,
          heating boolean,
          PRIMARY KEY (area_id, at)
        )"""
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS room_reading")
    op.execute("DROP TABLE IF EXISTS valve_change")
    op.execute("DROP TABLE IF EXISTS room_device")
    op.execute("DROP TABLE IF EXISTS room")
