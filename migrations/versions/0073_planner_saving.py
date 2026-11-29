"""The saving the planner expects from shifting loads, per day and load (anticipated, not measured).

Revision ID: 0073
Revises: 0072
Create Date: 2026-11-29
"""

from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE planner_saving (
          day date NOT NULL,
          load text NOT NULL,
          kwh double precision NOT NULL DEFAULT 0,
          anticipated_p double precision NOT NULL DEFAULT 0,
          updated_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (day, load)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS planner_saving")
