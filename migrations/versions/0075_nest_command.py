"""A log of every command World Assistant sends to the Nest (mode, heat target, Eco) and how Google answered.

Revision ID: 0075
Revises: 0074
Create Date: 2026-11-29
"""

from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE nest_command (
          id bigserial PRIMARY KEY,
          at timestamptz NOT NULL DEFAULT now(),
          device text NOT NULL,
          action text NOT NULL,
          value text,
          ok boolean NOT NULL,
          detail text
        )"""
    )
    op.execute("CREATE INDEX nest_command_at ON nest_command (at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS nest_command")
