"""Ecodan control decisions: what World Assistant would do (shadow) or did, and why, for the hot water.

Revision ID: 0071
Revises: 0070
Create Date: 2026-11-28
"""

from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ecodan_decision (
          id bigserial PRIMARY KEY,
          at timestamptz NOT NULL DEFAULT now(),
          device text,
          behaviour text NOT NULL,
          intent text NOT NULL,
          reason text NOT NULL,
          tank_c double precision,
          target_c double precision,
          mode text NOT NULL,
          acted text
        )""")
    op.execute("CREATE INDEX ecodan_decision_at ON ecodan_decision (at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ecodan_decision")
