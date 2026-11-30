"""Buzz: different accounts, repeated wording, history, confidence, alerts and trips.

buzz_slot   accounts (different accounts naming the area), incident_accounts, repeated (posts in a near-identical cluster)
buzz_area   where the history read has got to, whether the area is ready, whether alerts are on, and a trip's arrival time
buzz_flag   confidence, what was seen about repeated wording, and the news count at the time
buzz_alert  every alert the module would send, with whether it was sent (the shadow log to judge them by)

Still only counts: no post text and no account is kept.

Revision ID: 0079
Revises: 0078
Create Date: 2026-11-30
"""

from alembic import op

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE buzz_slot ADD COLUMN accounts integer NOT NULL DEFAULT 0, ADD COLUMN incident_accounts integer NOT NULL DEFAULT 0, "
               "ADD COLUMN repeated integer NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE buzz_area ADD COLUMN backfill_goal timestamptz, ADD COLUMN backfill_until timestamptz, ADD COLUMN backfilled_at timestamptz, "
               "ADD COLUMN ready_sent boolean NOT NULL DEFAULT false, ADD COLUMN notify boolean NOT NULL DEFAULT false, ADD COLUMN arrive_by timestamptz")
    op.execute("ALTER TABLE buzz_flag ADD COLUMN confidence jsonb, ADD COLUMN signals jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute(
        """
        CREATE TABLE buzz_alert (
          id text PRIMARY KEY,
          area_key text NOT NULL REFERENCES buzz_area (key) ON DELETE CASCADE,
          at timestamptz NOT NULL DEFAULT now(),
          recent integer NOT NULL,
          usual double precision NOT NULL,
          level text NOT NULL,
          reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
          terms jsonb NOT NULL DEFAULT '[]'::jsonb,
          would boolean NOT NULL,
          sent boolean NOT NULL DEFAULT false,
          why text
        )"""
    )
    op.execute("CREATE INDEX ix_buzz_alert_at ON buzz_alert (at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS buzz_alert")
    op.execute("ALTER TABLE buzz_flag DROP COLUMN IF EXISTS confidence, DROP COLUMN IF EXISTS signals")
    op.execute("ALTER TABLE buzz_area DROP COLUMN IF EXISTS backfill_goal, DROP COLUMN IF EXISTS backfill_until, DROP COLUMN IF EXISTS backfilled_at, "
               "DROP COLUMN IF EXISTS ready_sent, DROP COLUMN IF EXISTS notify, DROP COLUMN IF EXISTS arrive_by")
    op.execute("ALTER TABLE buzz_slot DROP COLUMN IF EXISTS accounts, DROP COLUMN IF EXISTS incident_accounts, DROP COLUMN IF EXISTS repeated")
