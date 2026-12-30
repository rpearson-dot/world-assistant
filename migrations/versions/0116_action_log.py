"""What World Assistant did, and why (app/actions.py): one line for each thing it changed in the house.

Revision ID: 0116
Revises: 0115
Create Date: 2026-12-30
"""

from alembic import op

revision = "0116"
down_revision = "0115"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE action_log (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), module text NOT NULL,
          what text NOT NULL, why text NOT NULL DEFAULT '', who text, ok boolean NOT NULL DEFAULT true, detail text
        )""")
    op.execute("CREATE INDEX ix_action_log_at ON action_log (at DESC, id DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS action_log")
