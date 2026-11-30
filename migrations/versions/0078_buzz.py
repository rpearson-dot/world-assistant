"""Buzz: what is being said about an area, as counts.

buzz_area    an area the module watches: a name to search for and a point, with when it was last read
buzz_slot    posts that mention the area, per 15 minutes: how many, how many about an incident, glad and unhappy
buzz_flag    a time the incident count was unusually high, with the kinds of incident and a few links (kept 14 days)

No post text and no author is kept: only counts, and links for the posts behind a flag.

Revision ID: 0078
Revises: 0077
Create Date: 2026-11-30
"""

from alembic import op

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE buzz_area (
          key text PRIMARY KEY,
          name text NOT NULL,
          lat double precision NOT NULL,
          lon double precision NOT NULL,
          watched_until timestamptz NOT NULL DEFAULT now() + interval '7 days',
          polled_at timestamptz,
          problem text
        )"""
    )
    op.execute(
        """
        CREATE TABLE buzz_slot (
          area_key text NOT NULL REFERENCES buzz_area (key) ON DELETE CASCADE,
          slot timestamptz NOT NULL,
          n integer NOT NULL DEFAULT 0,
          incident integer NOT NULL DEFAULT 0,
          positive integer NOT NULL DEFAULT 0,
          negative integer NOT NULL DEFAULT 0,
          PRIMARY KEY (area_key, slot)
        )"""
    )
    op.execute(
        """
        CREATE TABLE buzz_flag (
          id text PRIMARY KEY,
          area_key text NOT NULL REFERENCES buzz_area (key) ON DELETE CASCADE,
          seen_at timestamptz NOT NULL DEFAULT now(),
          recent integer NOT NULL,
          usual double precision NOT NULL,
          terms jsonb NOT NULL DEFAULT '[]'::jsonb,
          links jsonb NOT NULL DEFAULT '[]'::jsonb
        )"""
    )
    op.execute("CREATE INDEX ix_buzz_flag_seen ON buzz_flag (seen_at DESC)")


def downgrade() -> None:
    for t in ("buzz_flag", "buzz_slot", "buzz_area"):
        op.execute(f"DROP TABLE IF EXISTS {t}")
