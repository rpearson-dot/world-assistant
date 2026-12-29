"""Big events and parking (module "bigevents"): the big venues around home, from OpenStreetMap, and the fixtures read
from club and venue calendars. Car parks are asked for when wanted and kept in the cache, not here.

Revision ID: 0115
Revises: 0114
Create Date: 2026-12-29
"""

from alembic import op

revision = "0115"
down_revision = "0114"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE big_venue (
          id text PRIMARY KEY, name text NOT NULL, names text[] NOT NULL DEFAULT '{}', kind text NOT NULL, sport text,
          capacity int, lat double precision NOT NULL, lon double precision NOT NULL, seen_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE fixture (
          feed_id text NOT NULL, uid text NOT NULL, title text NOT NULL, starts timestamptz NOT NULL, ends timestamptz NOT NULL,
          all_day boolean NOT NULL DEFAULT false, location text, url text, venue_id text, seen_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (feed_id, uid)
        )""")
    op.execute("CREATE INDEX ix_fixture_starts ON fixture (starts)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS fixture")
    op.execute("DROP TABLE IF EXISTS big_venue")
